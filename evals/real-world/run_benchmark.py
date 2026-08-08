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


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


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
            oracle_blobs[case["name"]] = case_oracles
            receipts["cases"][case["name"]] = {
                "inputs": input_receipts,
                "oracle_sha256": {
                    name: sha256_bytes(content) for name, content in sorted(case_oracles.items())
                },
            }

    return input_blobs, oracle_blobs, receipts


def prepare_codex_home(home: Path, config: str, alloy6_skill: Path, external_root: Path) -> None:
    home.mkdir(parents=True, exist_ok=False)
    auth = Path.home() / ".codex" / "auth.json"
    if not auth.is_file():
        raise RuntimeError(f"Codex auth file not found: {auth}")
    (home / "auth.json").symlink_to(auth)
    skills = home / "skills"
    if config == "alloy6":
        shutil.copytree(alloy6_skill, skills / "alloy6")
    elif config == "alloy-more":
        shutil.copytree(external_root / ".opencode/skills/alloy-more", skills / "alloy-more")
    else:
        raise ValueError(f"Unknown configuration: {config}")


def prepare_run(
    run_dir: Path,
    task: Path,
    inputs: dict[str, bytes],
    alloy_jar: Path,
) -> None:
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "inputs").mkdir()
    (run_dir / "outputs").mkdir()
    shutil.copy2(task, run_dir / "TASK.md")
    for name, content in inputs.items():
        (run_dir / "inputs" / name).write_bytes(content)
    try:
        os.link(alloy_jar, run_dir / "alloy.jar")
    except OSError:
        shutil.copy2(alloy_jar, run_dir / "alloy.jar")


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
) -> tuple[bool, str]:
    kind = expectation["kind"]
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
        input_path, original = read_output(run_dir, expectation["input_path"])
        if output is None or original is None:
            missing = output_path if output is None else input_path
            return False, f"Missing file: {missing.relative_to(run_dir)}"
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
                ["java", "-jar", "alloy.jar", "commands", relative],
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
            passed = isinstance(actual, list) and set(actual) == set(expectation["values"])
            return passed, f"Observed {actual!r}; expected set {expectation['values']!r}"
        if not isinstance(actual, dict):
            return False, f"Expected object, observed {actual!r}"
        if kind == "json_trigger":
            passed = (
                actual.get("capability") == expectation["capability"]
                and actual.get("attribute") == expectation["attribute"]
                and isinstance(actual.get("values"), list)
                and set(actual["values"]) == set(expectation["values"])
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
    executor_exit: int,
    duration: float,
    usage: dict[str, int],
) -> dict[str, Any]:
    expectations = []
    for expectation in case["expectations"]:
        passed, evidence = grade_expectation(run_dir, case, expectation, oracle)
        expectations.append({"text": expectation["text"], "passed": passed, "evidence": evidence})
    passed_count = sum(item["passed"] for item in expectations)
    total = len(expectations)
    output_chars = sum(path.stat().st_size for path in (run_dir / "outputs").glob("**/*") if path.is_file())
    grading = {
        "expectations": expectations,
        "summary": {
            "passed": passed_count,
            "failed": total - passed_count,
            "total": total,
            "pass_rate": round(passed_count / total, 4),
        },
        "execution_metrics": {
            "tool_calls": {},
            "total_tool_calls": 0,
            "total_steps": 0,
            "errors_encountered": 0 if executor_exit == 0 else 1,
            "output_chars": output_chars,
            "transcript_chars": (run_dir / "transcript.jsonl").stat().st_size,
        },
        "timing": {},
        "claims": [],
        "user_notes_summary": {"uncertainties": [], "needs_review": [], "workarounds": []},
    }
    (run_dir / "grading.json").write_text(json.dumps(grading, indent=2) + "\n", encoding="utf-8")
    timing = {
        "total_tokens": usage["input_tokens"] + usage["output_tokens"],
        "duration_ms": round(duration * 1000),
        "total_duration_seconds": round(duration, 3),
        **usage,
    }
    (run_dir / "timing.json").write_text(json.dumps(timing, indent=2) + "\n", encoding="utf-8")
    return grading


def execute_one(
    run_dir: Path,
    home: Path,
    case: dict[str, Any],
    oracle: dict[str, bytes],
    model: str,
) -> tuple[Path, dict[str, Any]]:
    exit_code, duration, usage = run_executor(run_dir, home, model)
    return run_dir, grade_run(run_dir, case, oracle, exit_code, duration, usage)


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
            "pass_rate": metric_summary([float(item["pass_rate"]) for item in selected]),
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
        with tempfile.TemporaryDirectory(prefix="alloy-real-sources-") as temporary:
            _, oracles, _ = fetch_sources(Path(temporary), source_manifest["sources"], cases)
        for case in cases:
            eval_dir = workspace / f"eval-{case['id']}-{case['name']}"
            for config in configs:
                for run_number in range(1, args.runs + 1):
                    run_dir = eval_dir / config / f"run-{run_number}"
                    timing = load_json(run_dir / "timing.json")
                    usage = {
                        key: int(timing.get(key, 0))
                        for key in (
                            "input_tokens",
                            "cached_input_tokens",
                            "output_tokens",
                            "reasoning_output_tokens",
                        )
                    }
                    grade_run(
                        run_dir,
                        case,
                        oracles[case["name"]],
                        0,
                        float(timing["total_duration_seconds"]),
                        usage,
                    )
        aggregate(workspace, cases, configs, args.runs, args.model)
        return 0
    if workspace.exists():
        raise RuntimeError(f"Workspace already exists; choose a new path: {workspace}")
    if args.runs < 1:
        raise RuntimeError("--runs must be positive")

    with tempfile.TemporaryDirectory(prefix="alloy-real-sources-") as temporary:
        inputs, oracles, receipts = fetch_sources(
            Path(temporary), source_manifest["sources"], cases
        )

    workspace.mkdir(parents=True)
    (workspace / "source-receipts.json").write_text(
        json.dumps(receipts, indent=2) + "\n", encoding="utf-8"
    )
    homes = workspace / "codex-homes"
    homes.mkdir()
    for config in configs:
        prepare_codex_home(
            homes / config,
            config,
            args.alloy6_skill.resolve(),
            args.external_root.resolve(),
        )

    jobs: list[tuple[Path, Path, dict[str, Any], dict[str, bytes]]] = []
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
        }
        (eval_dir / "eval_metadata.json").write_text(
            json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
        )
        for config in configs:
            for run_number in range(1, args.runs + 1):
                run_dir = eval_dir / config / f"run-{run_number}"
                prepare_run(run_dir, task, inputs[case["name"]], args.alloy_jar.resolve())
                jobs.append((run_dir, homes / config, case, oracles[case["name"]]))

    failures = 0
    with ThreadPoolExecutor(max_workers=args.max_workers) as executor:
        futures = {
            executor.submit(execute_one, run_dir, home, case, oracle, args.model): run_dir
            for run_dir, home, case, oracle in jobs
        }
        for future in as_completed(futures):
            run_dir = futures[future]
            try:
                completed_dir, grading = future.result()
                print(
                    f"COMPLETE {completed_dir} pass_rate={grading['summary']['pass_rate']:.4f}",
                    flush=True,
                )
            except Exception as error:
                failures += 1
                print(f"FAILED {run_dir}: {error}", flush=True)

    if not failures:
        aggregate(workspace, cases, configs, args.runs, args.model)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
