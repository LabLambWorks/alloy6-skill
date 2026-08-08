#!/usr/bin/env python3
"""Run isolated Alloy skill comparisons with fresh Codex processes."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any


PROMPT = """Read TASK.md and every file under inputs/. Complete the task in this directory.
Use any installed skill that applies. Do not use the network. Write only the requested deliverables under outputs/.
Use the bundled alloy.jar to discover and execute every Alloy command before finishing. Do not claim a command passed unless you executed it.
"""


def load_manifest(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def prepare_codex_home(
    home: Path,
    configuration: str,
    alloy6_skill: Path,
    external_root: Path,
) -> None:
    home.mkdir(parents=True, exist_ok=False)
    auth = Path.home() / ".codex" / "auth.json"
    if not auth.is_file():
        raise RuntimeError(f"Codex auth file not found: {auth}")
    (home / "auth.json").symlink_to(auth)

    skills = home / "skills"
    if configuration == "alloy6":
        shutil.copytree(alloy6_skill, skills / "alloy6")
    elif configuration in {"external-suite", "external-both"}:
        shutil.copytree(external_root / ".opencode/skills/alloy", skills / "alloy")
        shutil.copytree(external_root / ".opencode/skills/alloy-more", skills / "alloy-more")
        if configuration == "external-both":
            (home / "AGENTS.md").write_text(
                "# External Alloy suite evaluation\n\n"
                "For every Alloy task, read both installed skills completely before acting:\n\n"
                f"- {skills / 'alloy/SKILL.md'}\n"
                f"- {skills / 'alloy-more/SKILL.md'}\n\n"
                "Synthesize their relevant instructions and still execute every model command.\n",
                encoding="utf-8",
            )
    elif configuration != "no-skill":
        raise ValueError(f"Unknown configuration: {configuration}")


def link_or_copy(source: Path, target: Path) -> None:
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def prepare_run(
    run_dir: Path,
    case: dict[str, Any],
    eval_root: Path,
    alloy_jar: Path,
) -> None:
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "inputs").mkdir()
    (run_dir / "outputs").mkdir()
    shutil.copy2(eval_root / case["task"], run_dir / "TASK.md")
    for relative in case.get("inputs", []):
        source = eval_root / relative
        shutil.copy2(source, run_dir / "inputs" / source.name)
    link_or_copy(alloy_jar, run_dir / "alloy.jar")


def parse_usage(transcript: str) -> dict[str, int]:
    usage: dict[str, int] = {}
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


def run_executor(
    run_dir: Path,
    codex_home: Path,
    model: str,
) -> tuple[int, float, dict[str, int]]:
    run_dir = run_dir.resolve()
    codex_home = codex_home.resolve()
    command = [
        "codex",
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "-C",
        str(run_dir),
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
    env["CODEX_HOME"] = str(codex_home)
    started = time.monotonic()
    completed = subprocess.run(
        command,
        cwd=run_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=900,
        check=False,
    )
    duration = time.monotonic() - started
    (run_dir / "transcript.jsonl").write_text(completed.stdout, encoding="utf-8")
    (run_dir / "executor.stderr").write_text(completed.stderr, encoding="utf-8")
    return completed.returncode, duration, parse_usage(completed.stdout)


def run_command(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=180,
        check=False,
    )


def regex_grade(run_dir: Path, expectation: dict[str, Any]) -> tuple[bool, str]:
    path = run_dir / expectation["path"]
    if not path.is_file():
        return False, f"Missing file: {expectation['path']}"
    content = path.read_text(encoding="utf-8", errors="replace")
    flags = re.MULTILINE | re.DOTALL
    kind = expectation["kind"]
    if kind == "regex":
        matched = re.search(expectation["pattern"], content, flags) is not None
        return matched, f"Pattern {'matched' if matched else 'not found'}: {expectation['pattern']}"
    if kind == "all_regex":
        missing = [
            pattern
            for pattern in expectation["patterns"]
            if re.search(pattern, content, flags) is None
        ]
        return not missing, "All patterns matched" if not missing else f"Missing patterns: {missing}"
    if kind == "forbidden_regex":
        match = re.search(expectation["pattern"], content, flags)
        return match is None, "Forbidden pattern absent" if match is None else f"Forbidden pattern found: {match.group(0)!r}"
    raise ValueError(f"Unsupported regex grade: {kind}")


def grade_alloy(
    run_dir: Path,
    model_relative: str,
    minimum_commands: int,
) -> tuple[bool, str]:
    model = run_dir / model_relative
    if not model.is_file():
        return False, f"Missing model: {model_relative}"
    commands = run_command(
        ["java", "-jar", "alloy.jar", "commands", model_relative],
        run_dir,
    )
    (run_dir / "alloy-commands.stdout").write_text(commands.stdout, encoding="utf-8")
    (run_dir / "alloy-commands.stderr").write_text(commands.stderr, encoding="utf-8")
    discovered = len(re.findall(r"(?m)^\d+\s+\.", commands.stdout))
    if commands.returncode != 0 or discovered < minimum_commands:
        return False, (
            f"Command discovery exit={commands.returncode}; discovered={discovered}; "
            f"required>={minimum_commands}"
        )

    results_dir = Path(tempfile.mkdtemp(prefix="alloy-results-", dir=run_dir))
    executed = run_command(
        [
            "java",
            "-jar",
            "alloy.jar",
            "exec",
            "-q",
            "-t",
            "none",
            "-o",
            str(results_dir),
            model_relative,
        ],
        run_dir,
    )
    (run_dir / "alloy-exec.stdout").write_text(executed.stdout, encoding="utf-8")
    (run_dir / "alloy-exec.stderr").write_text(executed.stderr, encoding="utf-8")
    passed = executed.returncode == 0
    return passed, (
        f"Discovered {discovered} commands; exec exit={executed.returncode}. "
        f"stderr={executed.stderr[-500:]!r}"
    )


def grade_run(
    run_dir: Path,
    case: dict[str, Any],
    executor_exit: int,
    duration: float,
    usage: dict[str, int],
) -> dict[str, Any]:
    graded: list[dict[str, Any]] = []
    alloy_result: tuple[bool, str] | None = None
    for expectation in case["expectations"]:
        kind = expectation["kind"]
        if kind == "file_exists":
            target = run_dir / expectation["path"]
            passed, evidence = target.is_file(), f"{'Found' if target.is_file() else 'Missing'} {expectation['path']}"
        elif kind in {"regex", "all_regex", "forbidden_regex"}:
            passed, evidence = regex_grade(run_dir, expectation)
        elif kind == "alloy_exec":
            if alloy_result is None:
                alloy_result = grade_alloy(
                    run_dir,
                    case["output_model"],
                    int(case["minimum_commands"]),
                )
            passed, evidence = alloy_result
        else:
            raise ValueError(f"Unknown expectation kind: {kind}")
        graded.append({"text": expectation["text"], "passed": passed, "evidence": evidence})

    passed_count = sum(1 for item in graded if item["passed"])
    total = len(graded)
    output_chars = sum(
        path.stat().st_size
        for path in (run_dir / "outputs").glob("**/*")
        if path.is_file()
    )
    total_tokens = usage["input_tokens"] + usage["output_tokens"]
    grading = {
        "expectations": graded,
        "summary": {
            "passed": passed_count,
            "failed": total - passed_count,
            "total": total,
            "pass_rate": round(passed_count / total, 4) if total else 0.0,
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
        "total_tokens": total_tokens,
        "duration_ms": round(duration * 1000),
        "total_duration_seconds": round(duration, 3),
        **usage,
    }
    (run_dir / "timing.json").write_text(json.dumps(timing, indent=2) + "\n", encoding="utf-8")
    return grading


def execute_one(
    run_dir: Path,
    codex_home: Path,
    case: dict[str, Any],
    model: str,
) -> tuple[str, dict[str, Any]]:
    exit_code, duration, usage = run_executor(run_dir, codex_home, model)
    grading = grade_run(run_dir, case, exit_code, duration, usage)
    return str(run_dir), grading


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
    parser.add_argument("--max-workers", type=int, default=3)
    parser.add_argument("--regrade", action="store_true")
    args = parser.parse_args()

    eval_root = Path(__file__).resolve().parent
    manifest = load_manifest(eval_root / "evals.json")
    configs = args.configs or ["alloy6", "no-skill"]
    cases = [
        case
        for case in manifest["cases"]
        if not args.case_names or case["name"] in args.case_names
    ]
    if not cases:
        raise RuntimeError("No eval cases selected")
    workspace = args.workspace.resolve()
    if args.regrade:
        if not workspace.is_dir():
            raise RuntimeError(f"Workspace does not exist for regrade: {workspace}")
        for case in cases:
            eval_dir = workspace / f"eval-{case['id']}-{case['name']}"
            for config in configs:
                for run_dir in sorted((eval_dir / config).glob("run-*")):
                    timing_path = run_dir / "timing.json"
                    timing = load_manifest(timing_path) if timing_path.is_file() else {}
                    transcript_path = run_dir / "transcript.jsonl"
                    transcript = transcript_path.read_text(encoding="utf-8") if transcript_path.is_file() else ""
                    usage = parse_usage(transcript)
                    grading = grade_run(
                        run_dir,
                        case,
                        0 if '"type":"turn.completed"' in transcript else 1,
                        float(timing.get("total_duration_seconds", 0.0)),
                        usage,
                    )
                    print(
                        f"REGRADED {run_dir} pass_rate={grading['summary']['pass_rate']:.4f}",
                        flush=True,
                    )
        return 0
    if workspace.exists():
        raise RuntimeError(f"Workspace already exists; choose a new iteration path: {workspace}")

    workspace.mkdir(parents=True)
    homes = workspace / "codex-homes"
    homes.mkdir()
    for config in configs:
        prepare_codex_home(
            homes / config,
            config,
            args.alloy6_skill.resolve(),
            args.external_root.resolve(),
        )

    jobs: list[tuple[Path, Path, dict[str, Any]]] = []
    for case in cases:
        eval_dir = workspace / f"eval-{case['id']}-{case['name']}"
        eval_dir.mkdir()
        metadata = {
            "eval_id": case["id"],
            "eval_name": case["name"],
            "prompt": (eval_root / case["task"]).read_text(encoding="utf-8"),
            "assertions": [item["text"] for item in case["expectations"]],
        }
        (eval_dir / "eval_metadata.json").write_text(
            json.dumps(metadata, indent=2) + "\n",
            encoding="utf-8",
        )
        for config in configs:
            for run_number in range(1, args.runs + 1):
                run_dir = eval_dir / config / f"run-{run_number}"
                prepare_run(run_dir, case, eval_root, args.alloy_jar.resolve())
                jobs.append((run_dir, homes / config, case))

    failures = 0
    with ThreadPoolExecutor(max_workers=args.max_workers) as executor:
        futures = {
            executor.submit(execute_one, run_dir, home, case, args.model): run_dir
            for run_dir, home, case in jobs
        }
        for future in as_completed(futures):
            run_dir = futures[future]
            try:
                completed_dir, grading = future.result()
                rate = grading["summary"]["pass_rate"]
                print(f"COMPLETE {completed_dir} pass_rate={rate:.4f}", flush=True)
            except Exception as error:
                failures += 1
                print(f"FAILED {run_dir}: {error}", flush=True)

    metadata = {
        "skill_name": manifest["skill_name"],
        "executor_model": args.model,
        "configurations": configs,
        "runs_per_configuration": args.runs,
        "cases": [case["name"] for case in cases],
    }
    (workspace / "run-metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n",
        encoding="utf-8",
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
