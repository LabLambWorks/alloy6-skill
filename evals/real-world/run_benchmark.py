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
KNOWN_EXPECTATION_KINDS = {
    "all_regex",
    "alloy_commands_many",
    "any_regex",
    "compound_all",
    "files_exist",
    "fixed_outputs_match",
    "fixed_outputs_match_ignoring_blank_lines",
    "fixed_outputs_match_normalized_whitespace",
    "forbidden_regex",
    "json_action",
    "json_equal",
    "json_set",
    "json_trigger",
    "javatypes_var_alpha_rename",
    "miniscript_repair_matches",
    "miniscript_scope_handling",
    "mixedproxy_release_acquire_repair",
    "scroll_fifo_repair",
    "nvidia_total_alpha_rename",
    "only_region_changed",
    "regex",
    "transform_output_matches",
    "vulkan_fr_repair",
}
KNOWN_COHORTS = {"development", "held-out"}


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def validate_relative_path(value: str, label: str) -> None:
    candidate = Path(value)
    if not value or candidate.is_absolute() or ".." in candidate.parts or "\\" in value:
        raise RuntimeError(f"Unsafe {label}: {value!r}")


def expectation_kinds(expectation: dict[str, Any]) -> list[str]:
    kind = expectation.get("kind")
    kinds = [kind] if isinstance(kind, str) else []
    if kind == "compound_all":
        checks = expectation.get("checks")
        if not isinstance(checks, list) or not checks:
            raise RuntimeError("compound_all requires nonempty checks")
        for check in checks:
            if not isinstance(check, dict):
                raise RuntimeError("compound_all checks must be objects")
            kinds.extend(expectation_kinds(check))
    return kinds


def validate_manifests(
    suite_root: Path,
    manifest: dict[str, Any],
    source_manifest: dict[str, Any],
) -> None:
    sources = source_manifest.get("sources")
    cases = manifest.get("cases")
    if not isinstance(sources, dict) or not sources:
        raise RuntimeError("Source manifest must contain sources")
    if not isinstance(cases, list) or not cases:
        raise RuntimeError("Evaluation manifest must contain cases")

    for source_name, source in sources.items():
        if not isinstance(source_name, str) or not isinstance(source, dict):
            raise RuntimeError("Source entries must be named objects")
        for key in ("repository", "revision", "license", "provenance"):
            if not isinstance(source.get(key), str) or not source[key]:
                raise RuntimeError(f"Source {source_name} is missing {key}")
        for key in ("revision", "fixed_revision"):
            value = source.get(key)
            if value is not None and re.fullmatch(r"[0-9a-f]{40}", value) is None:
                raise RuntimeError(f"Source {source_name} has invalid {key}: {value!r}")
        if source.get("license_path"):
            validate_relative_path(source["license_path"], f"license path for {source_name}")
            if re.fullmatch(r"[0-9a-f]{64}", source.get("license_sha256", "")) is None:
                raise RuntimeError(f"Source {source_name} has invalid license_sha256")

    seen_ids: set[int] = set()
    seen_names: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise RuntimeError("Case entries must be objects")
        case_id = case.get("id")
        case_name = case.get("name")
        if not isinstance(case_id, int) or case_id in seen_ids:
            raise RuntimeError(f"Duplicate or invalid case id: {case_id!r}")
        if not isinstance(case_name, str) or not case_name or case_name in seen_names:
            raise RuntimeError(f"Duplicate or invalid case name: {case_name!r}")
        seen_ids.add(case_id)
        seen_names.add(case_name)
        if case.get("cohort") not in KNOWN_COHORTS:
            raise RuntimeError(f"Case {case_name} has invalid cohort: {case.get('cohort')!r}")
        source_name = case.get("source")
        if source_name not in sources:
            raise RuntimeError(f"Case {case_name} references unknown source {source_name!r}")
        validate_relative_path(case.get("task", ""), f"task path for {case_name}")
        if not (suite_root / case["task"]).is_file():
            raise RuntimeError(f"Task file not found for {case_name}: {case['task']}")
        inputs = case.get("inputs")
        if not isinstance(inputs, list) or not inputs:
            raise RuntimeError(f"Case {case_name} must declare inputs")
        for relative in inputs:
            validate_relative_path(relative, f"input path for {case_name}")
        basenames = [Path(relative).name for relative in inputs]
        if len(basenames) != len(set(basenames)):
            raise RuntimeError(f"Case {case_name} has duplicate input basenames")

        fixed_outputs = case.get("fixed_outputs")
        transform = case.get("transform_output")
        if fixed_outputs is not None and transform is not None:
            raise RuntimeError(f"Case {case_name} declares conflicting oracle modes")
        if fixed_outputs is not None:
            if not isinstance(fixed_outputs, list) or not fixed_outputs:
                raise RuntimeError(f"Case {case_name} has invalid fixed_outputs")
            for relative in fixed_outputs:
                validate_relative_path(relative, f"fixed output path for {case_name}")
        if transform is not None:
            if not isinstance(transform, dict) or not all(
                isinstance(transform.get(key), str) and transform[key]
                for key in ("path", "old", "new")
            ):
                raise RuntimeError(f"Case {case_name} has invalid transform_output")
            validate_relative_path(transform["path"], f"transform path for {case_name}")
        if (fixed_outputs is not None or transform is not None) and not sources[source_name].get(
            "fixed_revision"
        ):
            raise RuntimeError(f"Case {case_name} needs a fixed source revision")

        expectations = case.get("expectations")
        if not isinstance(expectations, list) or not expectations:
            raise RuntimeError(f"Case {case_name} must declare expectations")
        kinds = [kind for item in expectations for kind in expectation_kinds(item)]
        unknown = sorted(set(kinds) - KNOWN_EXPECTATION_KINDS)
        if unknown:
            raise RuntimeError(f"Case {case_name} has unknown expectation kinds: {unknown}")
        for item in expectations:
            if not isinstance(item.get("text"), str) or not item["text"]:
                raise RuntimeError(f"Case {case_name} has an expectation without text")
            for key in ("path", "input_path"):
                if key in item:
                    validate_relative_path(item[key], f"expectation {key} for {case_name}")
            for relative in item.get("paths", []):
                validate_relative_path(relative, f"expectation path for {case_name}")


def skill_contamination_errors(
    skill_root: Path,
    cases: list[dict[str, Any]],
    sources: dict[str, Any],
) -> list[str]:
    text_files = [
        path
        for path in skill_root.rglob("*")
        if path.is_file() and not path.is_symlink() and path.suffix in {".md", ".als", ".py"}
    ]
    errors = []
    for case in cases:
        source = sources[case["source"]]
        patterns = [
            re.escape(case["name"]),
            re.escape(source["revision"]),
        ]
        if source.get("fixed_revision"):
            patterns.append(re.escape(source["fixed_revision"]))
        patterns.extend(case.get("skill_forbidden_patterns", []))
        for file_path in text_files:
            content = file_path.read_text(encoding="utf-8", errors="replace")
            for pattern in patterns:
                if re.search(pattern, content, re.MULTILINE | re.DOTALL):
                    errors.append(
                        f"skill contamination for {case['name']} in "
                        f"{file_path.relative_to(skill_root)}: {pattern}"
                    )
    return sorted(set(errors))


def output_integrity_errors(output_root: Path) -> list[str]:
    errors = []
    for candidate in output_root.rglob("*"):
        if candidate.is_symlink():
            errors.append(f"output symlink is not allowed: {candidate.relative_to(output_root)}")
        elif not candidate.is_file() and not candidate.is_dir():
            errors.append(f"unsupported output artifact: {candidate.relative_to(output_root)}")
    return errors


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
    if path.is_symlink() or not path.is_file():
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
        missing = [
            relative
            for relative in expectation["paths"]
            if (run_dir / relative).is_symlink() or not (run_dir / relative).is_file()
        ]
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

    if kind == "fixed_outputs_match_normalized_whitespace":
        differences = []

        def normalize_source(content: str) -> str:
            without_block_comments = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)
            without_line_comments = re.sub(r"//[^\r\n]*", "", without_block_comments)
            return re.sub(r"\s+", "", without_line_comments)

        for name, expected in oracle.items():
            output = run_dir / "outputs" / name
            if output.is_symlink() or not output.is_file():
                differences.append(f"missing or non-regular {name}")
                continue
            observed_normalized = normalize_source(
                output.read_text(encoding="utf-8", errors="replace")
            )
            expected_normalized = normalize_source(expected.decode("utf-8", errors="replace"))
            if observed_normalized != expected_normalized:
                differences.append(
                    f"{name} normalized_sha256={sha256_bytes(observed_normalized.encode())} "
                    f"expected={sha256_bytes(expected_normalized.encode())}"
                )
        return not differences, (
            "All outputs match accepted upstream tokens after comment and whitespace normalization"
            if not differences else "; ".join(differences)
        )

    if kind == "javatypes_var_alpha_rename":
        output_path, output = read_output(run_dir, "outputs/javatypes_soundness.als")
        original_bytes = trusted_inputs.get("javatypes_soundness.als")
        if output is None or original_bytes is None:
            return False, "Missing Java-types source pair"
        original_lines = original_bytes.decode("utf-8").splitlines()
        output_lines = output.splitlines()
        if len(original_lines) != len(output_lines):
            return False, "Line count changed outside the alpha-renaming repair"
        changed = [
            index
            for index, (before, after) in enumerate(zip(original_lines, output_lines))
            if before != after
        ]
        expected_changed = [
            index
            for index, line in enumerate(original_lines)
            if re.match(r"^\s*var\s*:\s*Variable,\s*$", line)
            or re.match(r"^\s*all\s+var\s*:\s*s\.vars\s*\|\s*$", line)
            or re.match(
                r"^\s*let\s+v\s*=\s*s\.holds\s*\[\s*var\s*\]\s*\|\s*"
                r"HasType\s*\[\s*v\s*,\s*var\.declType\s*\]\s*$",
                line,
            )
        ]
        if changed != expected_changed or len(changed) != 3:
            return False, (
                f"Expected only the three reserved-identifier lines to change; observed {changed}"
            )
        field_match = re.match(
            r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*Variable,\s*$",
            output_lines[changed[0]],
        )
        quantifier_match = re.match(
            r"^\s*all\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*s\.vars\s*\|\s*$",
            output_lines[changed[1]],
        )
        if not field_match or field_match.group(1) == "var" or not quantifier_match:
            return False, "Replacement bindings are not valid non-reserved identifiers"
        quantified = quantifier_match.group(1)
        if quantified == "var":
            return False, "Quantified binding still uses reserved var"
        use_pattern = re.compile(
            rf"^\s*let\s+v\s*=\s*s\.holds\s*\[\s*{re.escape(quantified)}\s*\]\s*\|\s*"
            rf"HasType\s*\[\s*v\s*,\s*{re.escape(quantified)}\.declType\s*\]\s*$"
        )
        if use_pattern.match(output_lines[changed[2]]) is None:
            return False, "Quantified binding references were not renamed consistently"
        return True, "Only the three reserved var binding/reference lines were alpha-renamed"

    if kind == "mixedproxy_release_acquire_repair":
        output_path, output = read_output(run_dir, "outputs/ptx.als")
        original_bytes = trusted_inputs.get("ptx.als")
        if output is None or original_bytes is None:
            return False, "Missing mixedproxy source pair"

        target_functions = ("sync", "release_sequence", "acquire_sequence")

        def split_functions(content: str) -> tuple[str, dict[str, str]]:
            bodies: dict[str, str] = {}
            remainder = content
            for name in target_functions:
                pattern = re.compile(
                    rf"(?ms)^fun\s+{re.escape(name)}\s*:\s*Op\s*->\s*Op\s*\{{(.*?)^\}}"
                )
                matches = list(pattern.finditer(remainder))
                if len(matches) != 1:
                    raise ValueError(f"Expected one {name} function, observed {len(matches)}")
                bodies[name] = matches[0].group(1)
                remainder = pattern.sub(f"fun {name}:Op->Op{{<BODY>}}", remainder, count=1)
            return remainder, bodies

        def code_only(content: str) -> str:
            without_block_comments = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)
            without_line_comments = re.sub(r"//[^\r\n]*", "", without_block_comments)
            return re.sub(r"\s+", "", without_line_comments)

        try:
            original_remainder, _ = split_functions(original_bytes.decode("utf-8"))
            output_remainder, bodies = split_functions(output)
        except ValueError as error:
            return False, str(error)
        if original_remainder != output_remainder:
            return False, "Lines outside sync/release_sequence/acquire_sequence changed"

        normalized = {name: code_only(body) for name, body in bodies.items()}
        if normalized["sync"] != "strong[release_sequence.^observation.acquire_sequence]":
            return False, "sync does not apply strong to the complete release/acquire chain"

        required_alternatives = {
            "release operation": (
                "strong[WriteRelease<:optional[po_loc]:>Write]",
                "(WriteRelease<:strong[optional[po_loc]]:>Write)",
            ),
            "release fence": (
                "strong[ReleaseFences<:^po:>Write]",
                "(ReleaseFences<:strong[^po]:>Write)",
            ),
            "acquire operation": (
                "strong[Read<:optional[po_loc]:>ReadAcquire]",
                "(Read<:strong[optional[po_loc]]:>ReadAcquire)",
            ),
            "acquire fence": (
                "strong[Read<:^po:>AcquireFences]",
                "(Read<:strong[^po]:>AcquireFences)",
            ),
        }
        combined_forms = {
            "release_sequence": (
                "strong[(WriteRelease<:optional[po_loc]:>Write)+"
                "(ReleaseFences<:^po:>Write)]"
            ),
            "acquire_sequence": (
                "strong[(Read<:optional[po_loc]:>ReadAcquire)+"
                "(Read<:^po:>AcquireFences)]"
            ),
        }
        combined = {
            name: body == combined_forms[name]
            for name, body in normalized.items()
            if name in combined_forms
        }
        missing = []
        for label, alternatives in required_alternatives.items():
            function_name = (
                "release_sequence" if label.startswith("release") else "acquire_sequence"
            )
            body = normalized[function_name]
            if not combined[function_name] and not any(
                alternative in body for alternative in alternatives
            ):
                missing.append(label)
        return not missing, (
            "All release/acquire arms use the canonical strength helper"
            if not missing else f"Missing or malformed arms: {missing}"
        )

    if kind == "scroll_fifo_repair":
        _, output = read_output(run_dir, "outputs/scroll_dynamics.als")
        if output is None:
            return False, "Missing outputs/scroll_dynamics.als"
        code = re.sub(r"/\*.*?\*/", "", output, flags=re.DOTALL)
        code = re.sub(r"//[^\r\n]*", "", code)
        code = re.sub(r"\s+", "", code)

        indexed_fifo = re.search(
            r"alli,j:Int\|\(?i>=0andi<jandj<#unfinalized_messagesand"
            r"unfinalized_messages\[j\]\.enforced_input\.txin"
            r"c\.diff\.block_inputs\.elems\)?implies"
            r"unfinalized_messages\[i\]\.enforced_input\.txin"
            r"c\.diff\.block_inputs\.elems",
            code,
        ) is not None
        subseq_fifo = re.search(
            r"allqm:unfinalized_messages\.elems\|\{?"
            r"qm\.enforced_input\.txinc\.diff\.block_inputs\.elemsimplies"
            r"unfinalized_messages\.subseq\[0,unfinalized_messages\.idxOf\[qm\]\]"
            r"\.elems\.enforced_input\.txinc\.diff\.block_inputs\.elems",
            code,
        ) is not None
        indexed_nested_fifo = re.search(
            r"alli:unfinalized_messages\.inds\|\{?"
            r"unfinalized_messages\[i\]\.enforced_input\.txin"
            r"c\.diff\.block_inputs\.elemsimplies"
            r"allj:unfinalized_messages\.inds\|j<iimplies"
            r"unfinalized_messages\[j\]\.enforced_input\.txin"
            r"c\.diff\.block_inputs\.elems",
            code,
        ) is not None
        constrained_set_fifo = re.search(
            r"letprocessed_enforced=\{qm:QueuedMessage\|.*?\}\|\{"
            r"allqm:processed_enforced\|\{?allprevious:QueuedMessage\|"
            r"previousinunfinalized_messages\.elemsand"
            r"unfinalized_messages\.idxOf\[previous\]<"
            r"unfinalized_messages\.idxOf\[qm\]implies"
            r"previous\.enforced_input\.txinc\.diff\.block_inputs\.elems",
            code,
        ) is not None

        indexed_advance = re.search(
            r"letconsecutive_processed=max\[\{i:Int\|.*?"
            r"allj:Int\|\(?j>=0andj<i\)?implies"
            r"unfinalized_messages\[j\]\.enforced_input\.txin"
            r"c\.diff\.block_inputs\.elems.*?\}\]\|\{?"
            r"ScrollL1\.next_unfinalized_index'=ScrollL1\.next_unfinalized_index"
            r"\.plus\[consecutive_processed\]",
            code,
        ) is not None
        subseq_advance = re.search(
            r"letprocessed_prefix=\{qm:QueuedMessage\|"
            r"qminunfinalized_messages\.elemsand"
            r"qm\.enforced_input\.txinc\.diff\.block_inputs\.elemsand"
            r"unfinalized_messages\.subseq\[0,unfinalized_messages\.idxOf\[qm\]\]"
            r"\.elems\.enforced_input\.txinc\.diff\.block_inputs\.elems\}\|\{?"
            r"ScrollL1\.next_unfinalized_index'=ScrollL1\.next_unfinalized_index"
            r"\.plus\[#processed_prefix\]",
            code,
        ) is not None
        indexed_prefix_advance = re.search(
            r"letprocessed_prefix=\{i:unfinalized_messages\.inds\|"
            r"allj:unfinalized_messages\.inds\|j<=iimplies"
            r"unfinalized_messages\[j\]\.enforced_input\.txin"
            r"c\.diff\.block_inputs\.elems\}\|\{?"
            r"ScrollL1\.next_unfinalized_index'=ScrollL1\.next_unfinalized_index"
            r"\.plus\[#processed_prefix\]",
            code,
        ) is not None
        constrained_set_advance = constrained_set_fifo and re.search(
            r"ScrollL1\.next_unfinalized_index'=ScrollL1\.next_unfinalized_index"
            r"\.plus\[#processed_enforced\]",
            code,
        ) is not None

        obligation = expectation.get("obligation")
        if obligation == "fifo_order":
            passed = (
                indexed_fifo or subseq_fifo or indexed_nested_fifo or constrained_set_fifo
            )
            return passed, (
                "FIFO prefix admission is enforced"
                if passed else "No recognized FIFO prefix admission"
            )
        if obligation == "prefix_advance":
            passed = (
                indexed_advance
                or subseq_advance
                or indexed_prefix_advance
                or constrained_set_advance
            )
            return passed, (
                "Index advances by a consecutive prefix"
                if passed else "No recognized consecutive-prefix advance"
            )
        if obligation == "non_arbitrary_count":
            passed = "processed_enforced" not in code or constrained_set_advance
            return passed, (
                "No arbitrary processed-message count remains"
                if passed else "processed_enforced remains without a recognized prefix constraint"
            )
        return False, f"Unknown scroll FIFO obligation: {obligation!r}"

    if kind == "vulkan_fr_repair":
        output_path, output = read_output(run_dir, "outputs/spirv.als")
        original_bytes = trusted_inputs.get("spirv.als")
        if output is None or original_bytes is None:
            return False, "Missing Vulkan source pair"

        def without_fr_block(content: str) -> list[str]:
            lines = content.splitlines()
            start = next(
                (index for index, line in enumerate(lines) if line.strip().startswith("// From-read")),
                None,
            )
            if start is None:
                raise ValueError("From-read comment not found")
            end = next(
                (
                    index
                    for index in range(start, len(lines))
                    if re.match(r"^\s*fr\s*=", lines[index])
                ),
                None,
            )
            if end is None:
                raise ValueError("fr definition not found")
            return [line.rstrip() for line in lines[:start] + lines[end + 1 :] if line.strip()]

        try:
            original_remainder = without_fr_block(original_bytes.decode("utf-8"))
            output_remainder = without_fr_block(output)
        except ValueError as error:
            return False, str(error)
        if original_remainder != output_remainder:
            return False, "Lines outside the From-read paragraph changed"
        definitions = re.findall(r"(?m)^\s*fr\s*=\s*(.+)$", output)
        if len(definitions) != 1:
            return False, f"Expected one fr definition, observed {len(definitions)}"
        definition = definitions[0]
        locord_forms = [
            r"~rf\s*\.\s*\(\s*\(\s*W\s*->\s*W\s*\)\s*&\s*locord\s*\)",
            r"~rf\s*\.\s*locord\s*\.\s*\(?\s*stor\s*\[\s*W\s*\]\s*\)?",
        ]
        required = [
            r"~rf\s*\.\s*asmo",
            r"stor\s*\[\s*RFINIT\s*\]\s*\)\s*\.\s*sloc\s*\.\s*\(\s*stor\s*\[\s*W\s*\]\s*\)\s*\)\s*-\s*iden",
        ]
        grouped_write_order = re.search(
            r"~rf\s*\.\s*\(\s*asmo\s*\+\s*\(\s*locord\s*&\s*"
            r"\(\s*W\s*->\s*W\s*\)\s*\)\s*\)",
            definition,
        ) is not None
        missing = [
            pattern
            for pattern in required
            if re.search(pattern, definition) is None
            and not (grouped_write_order and pattern == r"~rf\s*\.\s*asmo")
        ]
        if not grouped_write_order and not any(
            re.search(pattern, definition) is not None for pattern in locord_forms
        ):
            missing.insert(0, "write-to-write locord arm")
        return not missing, (
            "fr contains the locord, atomic-modification-order, and initialization arms"
            if not missing else f"Missing fr arms: {missing}"
        )

    if kind == "miniscript_repair_matches":
        name, expected = next(iter(oracle.items()))
        output = run_dir / "outputs" / name
        if not output.is_file():
            return False, f"Missing outputs/{name}"

        def normalize(content: str, allow_retained_scope: bool) -> list[str]:
            content = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)
            content = re.sub(r"//[^\r\n]*", "", content)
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
    validity_errors.extend(output_integrity_errors(run_dir / "outputs"))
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
    validate_manifests(suite_root, manifest, source_manifest)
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
    contamination_errors = skill_contamination_errors(
        args.alloy6_skill.resolve(), cases, source_manifest["sources"]
    )
    if contamination_errors:
        raise RuntimeError("Installable skill contains benchmark-specific material:\n" + "\n".join(contamination_errors))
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
                    validity_errors.extend(output_integrity_errors(run_dir / "outputs"))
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
