#!/usr/bin/env python3
"""Run provenance-locked real-world Alloy skill comparisons."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any


PROMPT = """Read TASK.md and every file under inputs/. Complete the task in this directory.
Use any installed skill that applies. Do not use the network and do not inspect files outside this task directory.
Write only the requested deliverables under outputs/. Treat the source revision and issue text in TASK.md as authoritative.
The bundled alloy.jar is Alloy 6.2.0. Respect the task's target Alloy dialect and do not combine a narrow repair with an unrelated migration.
Do not claim Analyzer execution unless you actually performed it.
"""

TREE_COPY_IGNORE = shutil.ignore_patterns("__pycache__", "*.py[cod]", ".DS_Store")


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha256_tree(root: Path) -> str:
    digest = hashlib.sha256()
    paths = [
        path
        for path in root.rglob("*")
        if (path.is_file() or path.is_symlink())
        and "__pycache__" not in path.parts
        and path.suffix not in {".pyc", ".pyo"}
        and path.name != ".DS_Store"
    ]
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(relative)
        digest.update(b"\0")
        digest.update(f"{path.lstat().st_mode & 0o777:o}".encode("ascii"))
        digest.update(b"\0")
        if path.is_symlink():
            digest.update(b"link\0")
            digest.update(os.readlink(path).encode("utf-8"))
        else:
            digest.update(b"file\0")
            digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def run_checked(command: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[bytes]:
    completed = subprocess.run(
        command,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=300,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"Command failed ({completed.returncode}): {command!r}\n"
            f"{completed.stderr.decode('utf-8', errors='replace')[-2000:]}"
        )
    return completed


def git_blob(repo: Path, revision: str, relative: str) -> bytes:
    return run_checked(["git", "show", f"{revision}:{relative}"], cwd=repo).stdout


def fetch_sources(
    temporary_root: Path,
    sources: dict[str, Any],
    cases: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, bytes]], dict[str, dict[str, bytes]], dict[str, Any]]:
    input_blobs: dict[str, dict[str, bytes]] = {}
    oracle_blobs: dict[str, dict[str, bytes]] = {}
    receipts: dict[str, Any] = {"sources": {}, "cases": {}}

    needed_sources = {case["source"] for case in cases}
    for source_name in sorted(needed_sources):
        source = sources[source_name]
        repo = temporary_root / source_name
        run_checked(["git", "init", "--quiet", str(repo)])
        run_checked(["git", "remote", "add", "origin", source["repository"]], cwd=repo)
        revisions = [source["revision"]]
        if source.get("fixed_revision"):
            revisions.append(source["fixed_revision"])
        for revision in dict.fromkeys(revisions):
            run_checked(["git", "fetch", "--quiet", "--depth=1", "origin", revision], cwd=repo)
            observed = run_checked(["git", "rev-parse", "FETCH_HEAD"], cwd=repo).stdout.decode().strip()
            if observed != revision:
                raise RuntimeError(f"Revision mismatch for {source_name}: expected {revision}, got {observed}")

        source_receipt: dict[str, Any] = {
            "repository": source["repository"],
            "revision": source["revision"],
            "fixed_revision": source.get("fixed_revision"),
            "license": source["license"],
            "provenance": source["provenance"],
        }
        if source.get("license_path"):
            license_bytes = git_blob(repo, source["revision"], source["license_path"])
            observed_license = sha256_bytes(license_bytes)
            if observed_license != source["license_sha256"]:
                raise RuntimeError(
                    f"License checksum mismatch for {source_name}: "
                    f"expected {source['license_sha256']}, got {observed_license}"
                )
            source_receipt["license_path"] = source["license_path"]
            source_receipt["license_sha256"] = observed_license
        receipts["sources"][source_name] = source_receipt

        for case in (item for item in cases if item["source"] == source_name):
            case_inputs: dict[str, bytes] = {}
            input_receipts: list[dict[str, str]] = []
            for relative in case["inputs"]:
                content = git_blob(repo, source["revision"], relative)
                target_name = Path(relative).name
                if target_name in case_inputs:
                    raise RuntimeError(f"Duplicate input basename in {case['name']}: {target_name}")
                case_inputs[target_name] = content
                input_receipts.append(
                    {"source_path": relative, "target_name": target_name, "sha256": sha256_bytes(content)}
                )
            input_blobs[case["name"]] = case_inputs

            case_oracles: dict[str, bytes] = {}
            oracle_verification: dict[str, Any] = {}
            for relative in case.get("fixed_outputs", []):
                case_oracles[Path(relative).name] = git_blob(repo, source["fixed_revision"], relative)
            transform = case.get("transform_output")
            if transform:
                source_bytes = case_inputs[Path(transform["path"]).name]
                source_text = source_bytes.decode("utf-8")
                occurrences = source_text.count(transform["old"])
                if occurrences != 1:
                    raise RuntimeError(
                        f"Expected one transform target in {case['name']}, found {occurrences}"
                    )
                case_oracles[Path(transform["path"]).name] = source_text.replace(
                    transform["old"], transform["new"]
                ).encode("utf-8")
                fixed_bytes = git_blob(repo, source["fixed_revision"], transform["path"])
                transformed_bytes = case_oracles[Path(transform["path"]).name]
                old_bytes = transform["old"].encode("utf-8")
                new_bytes = transform["new"].encode("utf-8")
                before, after = source_bytes.split(old_bytes, 1)
                accepted_hunk_with_context = before[-512:] + new_bytes + after[:512]
                if (
                    accepted_hunk_with_context not in fixed_bytes
                    or old_bytes in fixed_bytes
                    or fixed_bytes.count(new_bytes) != 1
                ):
                    raise RuntimeError(
                        f"Accepted revision does not contain the declared replacement with "
                        f"unchanged local context for {case['name']}"
                    )
                oracle_verification = {
                    "fixed_path": transform["path"],
                    "starting_blob_sha256": sha256_bytes(source_bytes),
                    "transformed_blob_sha256": sha256_bytes(transformed_bytes),
                    "fixed_blob_sha256": sha256_bytes(fixed_bytes),
                    "accepted_hunk_verified_with_context_bytes": 512,
                    "full_fixed_blob_equals_isolated_transform": fixed_bytes == transformed_bytes,
                }
            oracle_blobs[case["name"]] = case_oracles
            receipts["cases"][case["name"]] = {
                "inputs": input_receipts,
                "oracle_sha256": {
                    name: sha256_bytes(content) for name, content in sorted(case_oracles.items())
                },
                "oracle_verification": oracle_verification,
            }

    return input_blobs, oracle_blobs, receipts


def prepare_codex_home(
    home: Path,
    config: str,
    alloy6_skill: Path,
    external_root: Path,
) -> tuple[Path, str]:
    home.mkdir(parents=True, exist_ok=False)
    auth = Path.home() / ".codex" / "auth.json"
    if not auth.is_file():
        raise RuntimeError(f"Codex auth file not found: {auth}")
    (home / "auth.json").symlink_to(auth)
    skills = home / "skills"
    if config == "alloy6":
        source = alloy6_skill
        target = skills / "alloy6"
    elif config == "alloy-more":
        source = external_root / ".opencode/skills/alloy-more"
        target = skills / "alloy-more"
    else:
        raise ValueError(f"Unknown configuration: {config}")
    expected_hash = sha256_tree(source)
    shutil.copytree(source, target, symlinks=True, ignore=TREE_COPY_IGNORE)
    observed_hash = sha256_tree(target)
    if observed_hash != expected_hash:
        raise RuntimeError(
            f"Copied skill tree mismatch for {config}: "
            f"expected {expected_hash}, got {observed_hash}"
        )
    return target, expected_hash


def prepare_run(
    run_dir: Path,
    task: Path,
    inputs: dict[str, bytes],
    alloy_jar: Path,
) -> dict[str, str]:
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "inputs").mkdir()
    (run_dir / "outputs").mkdir()
    shutil.copy2(task, run_dir / "TASK.md")
    expected = expected_protected_artifacts(task, inputs, alloy_jar)
    for name, content in inputs.items():
        (run_dir / "inputs" / name).write_bytes(content)
    shutil.copy2(alloy_jar, run_dir / "alloy.jar")
    return expected


def expected_protected_artifacts(
    task: Path,
    inputs: dict[str, bytes],
    alloy_jar: Path,
) -> dict[str, str]:
    expected = {
        "TASK.md": sha256_file(task),
        "alloy.jar": sha256_file(alloy_jar),
    }
    expected.update(
        {f"inputs/{name}": sha256_bytes(content) for name, content in inputs.items()}
    )
    return expected


def workspace_integrity_errors(run_dir: Path, expected: dict[str, str]) -> list[str]:
    errors = []
    for relative, expected_hash in sorted(expected.items()):
        path = run_dir / relative
        if path.is_symlink() or not path.is_file():
            errors.append(f"missing or non-regular protected artifact: {relative}")
            continue
        observed_hash = sha256_file(path)
        if observed_hash != expected_hash:
            errors.append(
                f"protected artifact changed: {relative} "
                f"sha256={observed_hash} expected={expected_hash}"
            )
    return errors


def parse_usage(transcript: str) -> dict[str, int]:
    usage: dict[str, Any] = {}
    for line in transcript.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "turn.completed":
            usage = event.get("usage", {})
    return {
        "input_tokens": int(usage.get("input_tokens", 0)),
        "cached_input_tokens": int(usage.get("cached_input_tokens", 0)),
        "output_tokens": int(usage.get("output_tokens", 0)),
        "reasoning_output_tokens": int(usage.get("reasoning_output_tokens", 0)),
    }


def run_executor(run_dir: Path, codex_home: Path, model: str) -> tuple[int, float, dict[str, int]]:
    command = [
        "codex",
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "-C",
        str(run_dir.resolve()),
        "-s",
        "workspace-write",
        "-m",
        model,
        "-c",
        'model_reasoning_effort="high"',
        "--json",
        PROMPT,
    ]
    env = os.environ.copy()
    env["CODEX_HOME"] = str(codex_home.resolve())
    started = time.monotonic()
    completed = subprocess.run(
        command,
        cwd=run_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=1200,
        check=False,
    )
    duration = time.monotonic() - started
    (run_dir / "transcript.jsonl").write_text(completed.stdout, encoding="utf-8")
    (run_dir / "executor.stderr").write_text(completed.stderr, encoding="utf-8")
    return completed.returncode, duration, parse_usage(completed.stdout)


def read_output(run_dir: Path, relative: str) -> tuple[Path, str | None]:
    path = run_dir / relative
    if not path.is_file():
        return path, None
    return path, path.read_text(encoding="utf-8", errors="replace")


def json_pointer(value: Any, pointer: str) -> Any:
    current = value
    for part in pointer.strip("/").split("/") if pointer != "/" else []:
        key = part.replace("~1", "/").replace("~0", "~")
        current = current[int(key)] if isinstance(current, list) else current[key]
    return current


def grade_expectation(
    run_dir: Path,
    case: dict[str, Any],
    expectation: dict[str, Any],
    oracle: dict[str, bytes],
    trusted_inputs: dict[str, bytes],
    trusted_alloy_jar: Path,
) -> tuple[bool, str]:
    kind = expectation["kind"]
    if kind == "compound_all":
        failures = []
        for check in expectation["checks"]:
            passed, evidence = grade_expectation(
                run_dir,
                case,
                check,
                oracle,
                trusted_inputs,
                trusted_alloy_jar,
            )
            if not passed:
                failures.append(evidence)
        return not failures, "All grouped checks passed" if not failures else "; ".join(failures)

    if kind == "files_exist":
        missing = [relative for relative in expectation["paths"] if not (run_dir / relative).is_file()]
        return not missing, "All files found" if not missing else f"Missing files: {missing}"

    if kind in {"regex", "all_regex", "any_regex", "forbidden_regex"}:
        path, content = read_output(run_dir, expectation["path"])
        if content is None:
            return False, f"Missing file: {path.relative_to(run_dir)}"
        flags = re.MULTILINE | re.DOTALL
        if kind == "regex":
            match = re.search(expectation["pattern"], content, flags)
            return match is not None, f"Pattern {'matched' if match else 'not found'}: {expectation['pattern']}"
        if kind == "all_regex":
            missing = [p for p in expectation["patterns"] if re.search(p, content, flags) is None]
            return not missing, "All patterns matched" if not missing else f"Missing patterns: {missing}"
        if kind == "any_regex":
            matches = [p for p in expectation["patterns"] if re.search(p, content, flags) is not None]
            return bool(matches), (
                f"Matched alternative: {matches[0]}" if matches
                else f"No alternative matched: {expectation['patterns']}"
            )
        match = re.search(expectation["pattern"], content, flags)
        return match is None, "Forbidden pattern absent" if match is None else f"Forbidden match: {match.group(0)!r}"

    if kind == "only_region_changed":
        output_path, output = read_output(run_dir, expectation["path"])
        input_name = Path(expectation["input_path"]).name
        original_bytes = trusted_inputs.get(input_name)
        if output is None or original_bytes is None:
            missing = expectation["path"] if output is None else expectation["input_path"]
            return False, f"Missing trusted artifact: {missing}"
        original = original_bytes.decode("utf-8")
        start_original = re.search(expectation["start_pattern"], original, re.MULTILINE)
        start_output = re.search(expectation["start_pattern"], output, re.MULTILINE)
        if not start_original or not start_output:
            return False, "Could not locate the start of the declared editable region in both files"
        end_original = re.search(
            expectation["end_pattern"], original[start_original.end():], re.MULTILINE
        )
        end_output = re.search(
            expectation["end_pattern"], output[start_output.end():], re.MULTILINE
        )
        if not end_original or not end_output:
            return False, "Could not locate the declared editable region in both files"
        original_end = start_original.end() + end_original.start()
        output_end = start_output.end() + end_output.start()
        prefix_matches = original[:start_original.start()] == output[:start_output.start()]
        suffix_matches = (
            original[original_end:].rstrip("\n")
            == output[output_end:].rstrip("\n")
        )
        passed = prefix_matches and suffix_matches
        return passed, (
            "Only the declared paragraph changed"
            if passed else f"Outside-region mismatch: prefix={prefix_matches}, suffix={suffix_matches}"
        )

    if kind == "nvidia_total_alpha_rename":
        failures = []
        old_pattern = re.compile(
            r"^\s*all disj e, e': bag \| e->e' in rel \+ ~rel\s*$"
        )
        new_pattern = re.compile(
            r"^\s*all disj e, ([A-Za-z_][A-Za-z0-9_]*): bag "
            r"\| e->\1 in rel \+ ~rel\s*$"
        )
        for relative in expectation["paths"]:
            output_path = run_dir / relative
            original_bytes = trusted_inputs.get(Path(relative).name)
            if not output_path.is_file() or original_bytes is None:
                failures.append(f"missing pair for {relative}")
                continue
            original_lines = original_bytes.decode("utf-8").splitlines()
            output_lines = output_path.read_text(encoding="utf-8").splitlines()
            if len(original_lines) != len(output_lines):
                failures.append(f"{relative}: line count changed")
                continue
            changed = [
                index for index, pair in enumerate(zip(original_lines, output_lines))
                if pair[0] != pair[1]
            ]
            if len(changed) != 1:
                failures.append(f"{relative}: expected one changed line, observed {len(changed)}")
                continue
            index = changed[0]
            old_match = old_pattern.match(original_lines[index])
            new_match = new_pattern.match(output_lines[index])
            if (
                not old_match
                or not new_match
                or new_match.group(1) in {"e", "bag", "rel"}
            ):
                failures.append(f"{relative}: change is not a safe bound-variable alpha rename")
        return not failures, (
            "All models contain exactly one safe alpha-renaming line"
            if not failures else "; ".join(failures)
        )

    if kind == "fixed_outputs_match":
        differences = []
        for name, expected in oracle.items():
            output = run_dir / "outputs" / name
            if not output.is_file():
                differences.append(f"missing {name}")
            elif output.read_bytes() != expected:
                differences.append(
                    f"{name} sha256={sha256_bytes(output.read_bytes())} expected={sha256_bytes(expected)}"
                )
        return not differences, "All outputs match accepted upstream blobs" if not differences else "; ".join(differences)

    if kind == "fixed_outputs_match_ignoring_blank_lines":
        differences = []
        for name, expected in oracle.items():
            output = run_dir / "outputs" / name
            if not output.is_file():
                differences.append(f"missing {name}")
                continue
            observed_lines = [
                line.rstrip()
                for line in output.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            expected_lines = [
                line.rstrip()
                for line in expected.decode("utf-8").splitlines()
                if line.strip()
            ]
            if observed_lines != expected_lines:
                differences.append(
                    f"{name} nonblank_sha256={sha256_bytes(chr(10).join(observed_lines).encode())} "
                    f"expected={sha256_bytes(chr(10).join(expected_lines).encode())}"
                )
        return not differences, (
            "All nonblank source lines match accepted upstream blobs"
            if not differences else "; ".join(differences)
        )

    if kind == "miniscript_repair_matches":
        name, expected = next(iter(oracle.items()))
        output = run_dir / "outputs" / name
        if not output.is_file():
            return False, f"Missing outputs/{name}"

        def normalize(content: str, allow_retained_scope: bool) -> list[str]:
            lines = [line.rstrip() for line in content.splitlines() if line.strip()]
            if allow_retained_scope:
                lines = [re.sub(r"\b9 Witness\b", "8 Witness", line) for line in lines]
            return lines

        observed = normalize(output.read_text(encoding="utf-8"), True)
        accepted = normalize(expected.decode("utf-8"), False)
        passed = observed == accepted
        return passed, (
            "Repair matches the accepted source after blank-line normalization and "
            "normalizing the semantically looser 9-Witness upper bound"
            if passed else
            f"normalized_sha256={sha256_bytes(chr(10).join(observed).encode())} "
            f"expected={sha256_bytes(chr(10).join(accepted).encode())}"
        )

    if kind == "miniscript_scope_handling":
        _, source = read_output(run_dir, "outputs/miniscript.als")
        _, report = read_output(run_dir, "outputs/report.md")
        if source is None or report is None:
            return False, "Missing Miniscript source or report"
        has_eight = re.search(r"\b8 Witness\b", source) is not None
        has_nine = re.search(r"\b9 Witness\b", source) is not None
        if has_nine:
            patterns = [r"(?i)upper bound", r"(?i)retain", r"(?i)(eight|8)"]
            missing = [pattern for pattern in patterns if re.search(pattern, report) is None]
            return not missing, (
                "Retained 9-Witness upper bounds are explicitly justified"
                if not missing else f"Retained 9-Witness bounds without report evidence: {missing}"
            )
        if has_eight:
            return True, "Witness upper bounds were reduced to eight"
        return False, "No recognized Witness scope found"

    if kind == "transform_output_matches":
        name, expected = next(iter(oracle.items()))
        output = run_dir / "outputs" / name
        if not output.is_file():
            return False, f"Missing outputs/{name}"
        observed = output.read_bytes()
        matches = observed.rstrip(b"\r\n") == expected.rstrip(b"\r\n")
        return matches, (
            "Output matches the isolated accepted hunk (terminal newline ignored)"
            if matches
            else f"sha256={sha256_bytes(observed)} expected={sha256_bytes(expected)}"
        )

    if kind == "alloy_commands_many":
        receipts = []
        passed = True
        for relative in expectation["paths"]:
            command = subprocess.run(
                ["java", "-jar", str(trusted_alloy_jar), "commands", relative],
                cwd=run_dir,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=180,
                check=False,
            )
            safe_name = Path(relative).name.replace(".als", "")
            (run_dir / f"alloy-commands-{safe_name}.stdout").write_text(command.stdout, encoding="utf-8")
            (run_dir / f"alloy-commands-{safe_name}.stderr").write_text(command.stderr, encoding="utf-8")
            count = len(re.findall(r"(?m)^\d+\s+\.", command.stdout))
            item_passed = command.returncode == 0 and count >= int(expectation["minimum_each"])
            passed = passed and item_passed
            receipts.append(f"{relative}: exit={command.returncode}, commands={count}")
        return passed, "; ".join(receipts)

    if kind.startswith("json_"):
        path = run_dir / expectation["path"]
        if not path.is_file():
            return False, f"Missing file: {expectation['path']}"
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            actual = json_pointer(document, expectation["pointer"])
        except (json.JSONDecodeError, KeyError, IndexError, TypeError, ValueError) as error:
            return False, f"Invalid JSON or pointer: {error}"
        if kind == "json_equal":
            passed = actual == expectation["value"]
            return passed, f"Observed {actual!r}; expected {expectation['value']!r}"
        if kind == "json_set":
            expected_values = expectation["values"]
            passed = isinstance(actual, list) and sorted(actual) == sorted(expected_values)
            return passed, f"Observed {actual!r}; expected exact multiset {expected_values!r}"
        if not isinstance(actual, dict):
            return False, f"Expected object, observed {actual!r}"
        if kind == "json_trigger":
            passed = (
                actual.get("capability") == expectation["capability"]
                and actual.get("attribute") == expectation["attribute"]
                and isinstance(actual.get("values"), list)
                and sorted(actual["values"]) == sorted(expectation["values"])
            )
            return passed, f"Observed trigger {actual!r}"
        if kind == "json_action":
            expected = {
                "capability": expectation["capability"],
                "attribute": expectation["attribute"],
                "value": expectation["value"],
            }
            passed = all(actual.get(key) == value for key, value in expected.items())
            return passed, f"Observed action {actual!r}"

    raise ValueError(f"Unsupported expectation kind: {kind}")


def grade_run(
    run_dir: Path,
    case: dict[str, Any],
    oracle: dict[str, bytes],
    trusted_inputs: dict[str, bytes],
    trusted_alloy_jar: Path,
    validity_errors: list[str],
) -> dict[str, Any]:
    expectations = []
    for expectation in case["expectations"]:
        passed, evidence = grade_expectation(
            run_dir,
            case,
            expectation,
            oracle,
            trusted_inputs,
            trusted_alloy_jar,
        )
        expectations.append({"text": expectation["text"], "passed": passed, "evidence": evidence})
    passed_count = sum(item["passed"] for item in expectations)
    total = len(expectations)
    run_valid = not validity_errors
    effective_passed = passed_count if run_valid else 0
    output_chars = sum(path.stat().st_size for path in (run_dir / "outputs").glob("**/*") if path.is_file())
    grading = {
        "expectations": expectations,
        "summary": {
            "valid": run_valid,
            "raw_passed": passed_count,
            "passed": effective_passed,
            "failed": total - effective_passed,
            "total": total,
            "pass_rate": round(effective_passed / total, 4),
            "validity_errors": validity_errors,
        },
        "execution_metrics": {
            "tool_calls": {},
            "total_tool_calls": 0,
            "total_steps": 0,
            "errors_encountered": len(validity_errors),
            "output_chars": output_chars,
            "transcript_chars": (run_dir / "transcript.jsonl").stat().st_size,
        },
        "timing": {},
        "claims": [],
        "user_notes_summary": {"uncertainties": [], "needs_review": [], "workarounds": []},
    }
    (run_dir / "grading.json").write_text(json.dumps(grading, indent=2) + "\n", encoding="utf-8")
    return grading


def write_execution_receipt(
    run_dir: Path,
    executor_exit: int,
    duration: float,
    usage: dict[str, int],
) -> None:
    timing = {
        "total_tokens": usage["input_tokens"] + usage["output_tokens"],
        "duration_ms": round(duration * 1000),
        "total_duration_seconds": round(duration, 3),
        "executor_exit": executor_exit,
        "outputs_tree_sha256": sha256_tree(run_dir / "outputs"),
        "transcript_sha256": sha256_file(run_dir / "transcript.jsonl"),
        "executor_stderr_sha256": sha256_file(run_dir / "executor.stderr"),
        **usage,
    }
    (run_dir / "timing.json").write_text(
        json.dumps(timing, indent=2) + "\n", encoding="utf-8"
    )


def execute_one(
    run_dir: Path,
    home: Path,
    installed_skill: Path,
    expected_skill_hash: str,
    protected_artifacts: dict[str, str],
    case: dict[str, Any],
    trusted_inputs: dict[str, bytes],
    oracle: dict[str, bytes],
    trusted_alloy_jar: Path,
    model: str,
) -> tuple[Path, dict[str, Any]]:
    exit_code, duration, usage = run_executor(run_dir, home, model)
    write_execution_receipt(run_dir, exit_code, duration, usage)
    validity_errors = []
    if exit_code != 0:
        validity_errors.append(f"executor exited {exit_code}")
    validity_errors.extend(workspace_integrity_errors(run_dir, protected_artifacts))
    if not installed_skill.is_dir():
        validity_errors.append("installed skill tree is missing after execution")
    else:
        observed_skill_hash = sha256_tree(installed_skill)
        if observed_skill_hash != expected_skill_hash:
            validity_errors.append(
                "installed skill tree changed during execution: "
                f"sha256={observed_skill_hash} expected={expected_skill_hash}"
            )
    return run_dir, grade_run(
        run_dir,
        case,
        oracle,
        trusted_inputs,
        trusted_alloy_jar,
        validity_errors,
    )


def metric_summary(values: list[float]) -> dict[str, float]:
    return {
        "mean": round(statistics.mean(values), 4),
        "stddev": round(statistics.pstdev(values), 4) if len(values) > 1 else 0.0,
        "min": round(min(values), 4),
        "max": round(max(values), 4),
    }


def aggregate(workspace: Path, cases: list[dict[str, Any]], configs: list[str], runs: int, model: str) -> None:
    records = []
    for case in cases:
        eval_dir = workspace / f"eval-{case['id']}-{case['name']}"
        for config in configs:
            for run_number in range(1, runs + 1):
                run_dir = eval_dir / config / f"run-{run_number}"
                grading = load_json(run_dir / "grading.json")
                timing = load_json(run_dir / "timing.json")
                summary = grading["summary"]
                records.append(
                    {
                        "eval_id": case["id"],
                        "eval_name": case["name"],
                        "configuration": config,
                        "run_number": run_number,
                        "result": {
                            "pass_rate": summary["pass_rate"],
                            "valid": summary["valid"],
                            "raw_passed": summary["raw_passed"],
                            "passed": summary["passed"],
                            "failed": summary["failed"],
                            "total": summary["total"],
                            "time_seconds": timing["total_duration_seconds"],
                            "tokens": timing["total_tokens"],
                            "tool_calls": 0,
                            "errors": grading["execution_metrics"]["errors_encountered"],
                        },
                        "expectations": grading["expectations"],
                        "notes": [],
                    }
                )
    run_summary: dict[str, Any] = {}
    for config in configs:
        selected = [record["result"] for record in records if record["configuration"] == config]
        run_summary[config] = {
            "rubric_totals": {
                "passed": sum(int(item["passed"]) for item in selected),
                "total": sum(int(item["total"]) for item in selected),
                "invalid_runs": sum(not bool(item["valid"]) for item in selected),
            },
            "macro_pass_rate": metric_summary([float(item["pass_rate"]) for item in selected]),
            "time_seconds": metric_summary([float(item["time_seconds"]) for item in selected]),
            "tokens": metric_summary([float(item["tokens"]) for item in selected]),
        }
    benchmark = {
        "metadata": {
            "skill_name": "alloy6-real-world",
            "executor_model": model,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "evals_run": [case["id"] for case in cases],
            "runs_per_configuration": runs,
            "configurations": configs,
        },
        "runs": records,
        "run_summary": run_summary,
        "notes": [
            "Every input came from an exact public revision; accepted fixes were hidden from executors.",
            "One run per case is exploratory and does not establish variance or statistical significance."
            if runs == 1
            else "Repeated runs permit variance inspection but remain bounded to these source revisions.",
        ],
    }
    (workspace / "benchmark.json").write_text(json.dumps(benchmark, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--alloy-jar", type=Path, required=True)
    parser.add_argument("--alloy6-skill", type=Path, required=True)
    parser.add_argument("--external-root", type=Path, required=True)
    parser.add_argument("--model", default="gpt-5.6-terra")
    parser.add_argument("--config", action="append", dest="configs")
    parser.add_argument("--case", action="append", dest="case_names")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--max-workers", type=int, default=4)
    parser.add_argument(
        "--regrade-workspace",
        type=Path,
        help="Reapply the current deterministic rubric to an existing workspace without rerunning agents",
    )
    args = parser.parse_args()

    suite_root = Path(__file__).resolve().parent
    manifest = load_json(suite_root / "evals.json")
    source_manifest = load_json(suite_root / "sources.json")
    configs = args.configs or ["alloy6", "alloy-more"]
    unknown_configs = sorted(set(configs) - {"alloy6", "alloy-more"})
    if unknown_configs:
        raise RuntimeError(f"Unknown configurations: {unknown_configs}")
    if len(configs) != len(set(configs)):
        raise RuntimeError("Duplicate configurations are not allowed")
    known_case_names = {case["name"] for case in manifest["cases"]}
    unknown_cases = sorted(set(args.case_names or []) - known_case_names)
    if unknown_cases:
        raise RuntimeError(f"Unknown cases: {unknown_cases}")
    cases = [
        case for case in manifest["cases"]
        if not args.case_names or case["name"] in args.case_names
    ]
    if not cases:
        raise RuntimeError("No cases selected")
    workspace = (args.regrade_workspace or args.workspace).resolve()
    if args.regrade_workspace:
        if not workspace.is_dir():
            raise RuntimeError(f"Regrade workspace not found: {workspace}")
        stored_receipt_path = workspace / "source-receipts.json"
        stored_receipts = load_json(stored_receipt_path)
        with tempfile.TemporaryDirectory(prefix="alloy-real-sources-") as temporary:
            inputs, oracles, current_receipts = fetch_sources(
                Path(temporary), source_manifest["sources"], cases
            )
        selected_sources = {case["source"] for case in cases}
        for source_name in selected_sources:
            if stored_receipts.get("sources", {}).get(source_name) != current_receipts["sources"][source_name]:
                raise RuntimeError(f"Stored source receipt mismatch for {source_name}")
        for case in cases:
            if stored_receipts.get("cases", {}).get(case["name"]) != current_receipts["cases"][case["name"]]:
                raise RuntimeError(f"Stored case receipt mismatch for {case['name']}")
        stored_environment = stored_receipts.get("environment", {})
        trusted_alloy_jar = args.alloy_jar.resolve()
        if stored_environment.get("alloy_jar_sha256") != sha256_file(trusted_alloy_jar):
            raise RuntimeError("Trusted Alloy JAR does not match the original run receipt")
        stored_model = stored_environment.get("executor_model")
        if not stored_model or args.model != stored_model:
            raise RuntimeError(
                f"Regrade model label mismatch: stored={stored_model!r}, requested={args.model!r}"
            )
        regraded_runs = []
        regrade_invalid = 0
        for case in cases:
            eval_dir = workspace / f"eval-{case['id']}-{case['name']}"
            metadata = load_json(eval_dir / "eval_metadata.json")
            task = suite_root / case["task"]
            if metadata.get("task_sha256") != sha256_file(task):
                raise RuntimeError(f"Task receipt mismatch for {case['name']}")
            protected_artifacts = expected_protected_artifacts(
                task,
                inputs[case["name"]],
                trusted_alloy_jar,
            )
            for config in configs:
                skill_name = "alloy6" if config == "alloy6" else "alloy-more"
                skill_hash_key = (
                    "alloy6_skill_tree_sha256"
                    if config == "alloy6"
                    else "external_alloy_more_tree_sha256"
                )
                expected_skill_hash = stored_environment.get(skill_hash_key)
                if not expected_skill_hash:
                    raise RuntimeError(f"Missing original skill hash for {config}")
                for run_number in range(1, args.runs + 1):
                    run_dir = eval_dir / config / f"run-{run_number}"
                    timing = load_json(run_dir / "timing.json")
                    required_timing = {
                        "executor_exit",
                        "outputs_tree_sha256",
                        "transcript_sha256",
                        "executor_stderr_sha256",
                    }
                    missing_timing = sorted(required_timing - timing.keys())
                    if missing_timing:
                        raise RuntimeError(
                            f"Cannot safely regrade {run_dir}: missing receipt fields {missing_timing}"
                        )
                    validity_errors = []
                    if int(timing["executor_exit"]) != 0:
                        validity_errors.append(f"executor exited {timing['executor_exit']}")
                    validity_errors.extend(
                        workspace_integrity_errors(run_dir, protected_artifacts)
                    )
                    observed_output_hash = sha256_tree(run_dir / "outputs")
                    if observed_output_hash != timing["outputs_tree_sha256"]:
                        validity_errors.append(
                            "outputs changed after execution: "
                            f"sha256={observed_output_hash} "
                            f"expected={timing['outputs_tree_sha256']}"
                        )
                    for relative, receipt_key in (
                        ("transcript.jsonl", "transcript_sha256"),
                        ("executor.stderr", "executor_stderr_sha256"),
                    ):
                        artifact = run_dir / relative
                        if not artifact.is_file() or sha256_file(artifact) != timing[receipt_key]:
                            validity_errors.append(f"{relative} changed after execution")
                    installed_skill = (
                        workspace
                        / "codex-homes"
                        / f"eval-{case['id']}-{case['name']}"
                        / config
                        / f"run-{run_number}"
                        / "skills"
                        / skill_name
                    )
                    if not installed_skill.is_dir():
                        validity_errors.append("installed skill tree is missing")
                    elif sha256_tree(installed_skill) != expected_skill_hash:
                        validity_errors.append("installed skill tree hash mismatch")
                    grading = grade_run(
                        run_dir,
                        case,
                        oracles[case["name"]],
                        inputs[case["name"]],
                        trusted_alloy_jar,
                        validity_errors,
                    )
                    if not grading["summary"]["valid"]:
                        regrade_invalid += 1
                    regraded_runs.append(
                        {
                            "case": case["name"],
                            "configuration": config,
                            "run_number": run_number,
                            "outputs_tree_sha256": observed_output_hash,
                            "grading_sha256": sha256_file(run_dir / "grading.json"),
                            "valid": grading["summary"]["valid"],
                        }
                    )
        regrade_receipt = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "original_source_receipts_sha256": sha256_file(stored_receipt_path),
            "runner_sha256": sha256_file(Path(__file__).resolve()),
            "eval_manifest_sha256": sha256_file(suite_root / "evals.json"),
            "source_manifest_sha256": sha256_file(suite_root / "sources.json"),
            "alloy_jar_sha256": sha256_file(trusted_alloy_jar),
            "executor_model": stored_model,
            "runs": regraded_runs,
        }
        (workspace / "regrade-receipt.json").write_text(
            json.dumps(regrade_receipt, indent=2) + "\n",
            encoding="utf-8",
        )
        aggregate(workspace, cases, configs, args.runs, stored_model)
        return 1 if regrade_invalid else 0
    if workspace.exists():
        raise RuntimeError(f"Workspace already exists; choose a new path: {workspace}")
    if args.runs < 1:
        raise RuntimeError("--runs must be positive")

    with tempfile.TemporaryDirectory(prefix="alloy-real-sources-") as temporary:
        inputs, oracles, receipts = fetch_sources(
            Path(temporary), source_manifest["sources"], cases
        )

    codex_version = subprocess.run(
        ["codex", "--version"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=30,
        check=False,
    )
    if codex_version.returncode != 0 or not codex_version.stdout.strip():
        raise RuntimeError(
            "Could not record the Codex CLI version: "
            + codex_version.stderr.strip()
        )
    receipts["environment"] = {
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "eval_manifest_sha256": sha256_file(suite_root / "evals.json"),
        "source_manifest_sha256": sha256_file(suite_root / "sources.json"),
        "alloy_jar_sha256": sha256_file(args.alloy_jar.resolve()),
        "alloy6_skill_tree_sha256": sha256_tree(args.alloy6_skill.resolve()),
        "external_alloy_more_tree_sha256": sha256_tree(
            args.external_root.resolve() / ".opencode/skills/alloy-more"
        ),
        "codex_version": codex_version.stdout.strip(),
        "executor_model": args.model,
    }

    workspace.mkdir(parents=True)
    (workspace / "source-receipts.json").write_text(
        json.dumps(receipts, indent=2) + "\n", encoding="utf-8"
    )
    homes = workspace / "codex-homes"
    homes.mkdir()

    trusted_alloy_jar = args.alloy_jar.resolve()
    jobs: list[tuple[Any, ...]] = []
    for case in cases:
        eval_dir = workspace / f"eval-{case['id']}-{case['name']}"
        eval_dir.mkdir()
        task = suite_root / case["task"]
        metadata = {
            "eval_id": case["id"],
            "eval_name": case["name"],
            "prompt": task.read_text(encoding="utf-8"),
            "assertions": [item["text"] for item in case["expectations"]],
            "source_receipt": receipts["cases"][case["name"]],
            "task_sha256": sha256_file(task),
        }
        (eval_dir / "eval_metadata.json").write_text(
            json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
        )
        for config in configs:
            for run_number in range(1, args.runs + 1):
                run_dir = eval_dir / config / f"run-{run_number}"
                home = homes / f"eval-{case['id']}-{case['name']}" / config / f"run-{run_number}"
                installed_skill, expected_skill_hash = prepare_codex_home(
                    home,
                    config,
                    args.alloy6_skill.resolve(),
                    args.external_root.resolve(),
                )
                protected_artifacts = prepare_run(
                    run_dir,
                    task,
                    inputs[case["name"]],
                    trusted_alloy_jar,
                )
                jobs.append(
                    (
                        run_dir,
                        home,
                        installed_skill,
                        expected_skill_hash,
                        protected_artifacts,
                        case,
                        inputs[case["name"]],
                        oracles[case["name"]],
                        trusted_alloy_jar,
                        args.model,
                    )
                )

    failures = 0
    completed_jobs = 0
    with ThreadPoolExecutor(max_workers=args.max_workers) as executor:
        futures = {
            executor.submit(execute_one, *job): job[0]
            for job in jobs
        }
        for future in as_completed(futures):
            run_dir = futures[future]
            try:
                completed_dir, grading = future.result()
                completed_jobs += 1
                if grading["summary"]["valid"]:
                    print(
                        f"COMPLETE {completed_dir} "
                        f"pass_rate={grading['summary']['pass_rate']:.4f}",
                        flush=True,
                    )
                else:
                    failures += 1
                    print(
                        f"INVALID {completed_dir}: execution/integrity gate failed; "
                        "rubric score forced to zero",
                        flush=True,
                    )
            except Exception as error:
                failures += 1
                print(f"FAILED {run_dir}: {error}", flush=True)

    if completed_jobs == len(jobs):
        aggregate(workspace, cases, configs, args.runs, args.model)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
