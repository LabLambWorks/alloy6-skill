#!/usr/bin/env python3
"""Regression tests for the deterministic real-world benchmark grader."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_benchmark import (
    grade_expectation,
    grade_run,
    prepare_run,
    sha256_tree,
    workspace_integrity_errors,
    write_execution_receipt,
)


class BenchmarkGraderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.directory.name)
        (self.run_dir / "inputs").mkdir()
        (self.run_dir / "outputs").mkdir()
        (self.run_dir / "transcript.jsonl").write_text("", encoding="utf-8")
        (self.run_dir / "executor.stderr").write_text("", encoding="utf-8")
        self.jar = self.run_dir / "trusted.jar"
        self.jar.write_bytes(b"trusted")

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_nonzero_executor_exit_invalidates_an_otherwise_passing_run(self) -> None:
        (self.run_dir / "outputs" / "answer.txt").write_text("answer\n", encoding="utf-8")
        case = {
            "expectations": [
                {
                    "text": "answer exists",
                    "kind": "files_exist",
                    "paths": ["outputs/answer.txt"],
                }
            ]
        }
        usage = {
            "input_tokens": 0,
            "cached_input_tokens": 0,
            "output_tokens": 0,
            "reasoning_output_tokens": 0,
        }
        write_execution_receipt(self.run_dir, 7, 0.1, usage)
        grading = grade_run(
            self.run_dir,
            case,
            {},
            {},
            self.jar,
            ["executor exited 7"],
        )
        self.assertFalse(grading["summary"]["valid"])
        self.assertEqual(1, grading["summary"]["raw_passed"])
        self.assertEqual(0, grading["summary"]["passed"])
        self.assertEqual(7, json.loads((self.run_dir / "timing.json").read_text())["executor_exit"])

    def test_miniscript_accepts_a_justified_looser_witness_upper_bound(self) -> None:
        (self.run_dir / "outputs" / "miniscript.als").write_text(
            "run main for 9 Witness\n// two of Sig\n",
            encoding="utf-8",
        )
        (self.run_dir / "outputs" / "report.md").write_text(
            "The retained 9-Witness scope is an upper bound; only eight types remain.\n",
            encoding="utf-8",
        )
        oracle = {"miniscript.als": b"run main for 8 Witness\n// two of Sig\n"}
        matches, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "miniscript_repair_matches"},
            oracle,
            {},
            self.jar,
        )
        scope, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "miniscript_scope_handling"},
            oracle,
            {},
            self.jar,
        )
        self.assertTrue(matches)
        self.assertTrue(scope)

    def test_json_trigger_rejects_duplicate_values(self) -> None:
        (self.run_dir / "outputs" / "report.json").write_text(
            json.dumps(
                {
                    "trigger": {
                        "capability": "switch0",
                        "attribute": "switch",
                        "values": ["on", "on"],
                    }
                }
            ),
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {
                "kind": "json_trigger",
                "path": "outputs/report.json",
                "pointer": "/trigger",
                "capability": "switch0",
                "attribute": "switch",
                "values": ["on", "off"],
            },
            {},
            {},
            self.jar,
        )
        self.assertFalse(passed)

    def test_alpha_rename_rejects_shadowing_the_free_relation(self) -> None:
        original = "pred total [rel: bag->bag] {\n  all disj e, e': bag | e->e' in rel + ~rel\n}\n"
        (self.run_dir / "outputs" / "model.als").write_text(
            original.replace("e': bag", "rel: bag").replace("e->e'", "e->rel"),
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "nvidia_total_alpha_rename", "paths": ["outputs/model.als"]},
            {},
            {"model.als": original.encode("utf-8")},
            self.jar,
        )
        self.assertFalse(passed)

    def test_report_wording_variants_are_graded_semantically(self) -> None:
        manifest = json.loads(
            Path(__file__).with_name("evals.json").read_text(encoding="utf-8")
        )
        cases = {case["id"]: case for case in manifest["cases"]}
        nvidia_check = cases[101]["expectations"][3]
        miniscript_check = cases[102]["expectations"][5]

        report = self.run_dir / "outputs" / "report.md"
        report.write_text(
            "Alloy 6 treats a trailing ASCII quote as the temporal prime operator.\n",
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir, {}, nvidia_check, {}, {}, self.jar
        )
        self.assertTrue(passed)

        report.write_text(
            "The runtime environment is not represented by this model, so the "
            "unsupported relation was removed instead of adding a new fact.\n",
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir, {}, miniscript_check, {}, {}, self.jar
        )
        self.assertTrue(passed)

        report.write_text("The relation was removed.\n", encoding="utf-8")
        passed, _ = grade_expectation(
            self.run_dir, {}, miniscript_check, {}, {}, self.jar
        )
        self.assertFalse(passed)

    def test_mixed_miniscript_scopes_require_retention_justification(self) -> None:
        (self.run_dir / "outputs" / "miniscript.als").write_text(
            "run main for 8 Witness\ncheck safe for 9 Witness\n",
            encoding="utf-8",
        )
        (self.run_dir / "outputs" / "report.md").write_text(
            "Witness scopes were reduced.\n",
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "miniscript_scope_handling"},
            {},
            {},
            self.jar,
        )
        self.assertFalse(passed)

    def test_prepare_run_copies_and_integrity_checks_protected_artifacts(self) -> None:
        source_task = self.run_dir / "source-task.md"
        source_task.write_text("task\n", encoding="utf-8")
        source_jar = self.run_dir / "source.jar"
        source_jar.write_bytes(b"jar")
        prepared = self.run_dir / "prepared"
        expected = prepare_run(
            prepared,
            source_task,
            {"model.als": b"sig A {}\n"},
            source_jar,
        )
        self.assertNotEqual(source_jar.stat().st_ino, (prepared / "alloy.jar").stat().st_ino)
        self.assertEqual([], workspace_integrity_errors(prepared, expected))
        (prepared / "inputs" / "model.als").write_text("changed\n", encoding="utf-8")
        self.assertIn(
            "protected artifact changed: inputs/model.als",
            workspace_integrity_errors(prepared, expected)[0],
        )

    def test_tree_hash_ignores_python_cache_but_tracks_file_modes(self) -> None:
        tree = self.run_dir / "tree"
        tree.mkdir()
        source = tree / "script.py"
        source.write_text("print('ok')\n", encoding="utf-8")
        original_hash = sha256_tree(tree)
        cache = tree / "__pycache__"
        cache.mkdir()
        (cache / "script.pyc").write_bytes(b"cache")
        self.assertEqual(original_hash, sha256_tree(tree))
        source.chmod(0o755)
        self.assertNotEqual(original_hash, sha256_tree(tree))


if __name__ == "__main__":
    unittest.main()
