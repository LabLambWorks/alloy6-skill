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
    output_integrity_errors,
    prepare_run,
    sha256_tree,
    skill_contamination_errors,
    validate_manifests,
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

        report.write_text(
            "The unsupported relation was removed. No private-key availability "
            "fact or replacement assertion was added.\n",
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir, {}, miniscript_check, {}, {}, self.jar
        )
        self.assertTrue(passed)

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

    def test_manifest_validation_rejects_duplicate_ids_and_path_escape(self) -> None:
        suite = self.run_dir / "suite"
        (suite / "tasks").mkdir(parents=True)
        (suite / "tasks" / "case.md").write_text("task\n", encoding="utf-8")
        sources = {
            "sources": {
                "source": {
                    "repository": "https://example.invalid/repo.git",
                    "revision": "a" * 40,
                    "license": "MIT",
                    "provenance": "https://example.invalid/change",
                }
            }
        }
        case = {
            "id": 1,
            "name": "case",
            "cohort": "held-out",
            "source": "source",
            "task": "tasks/case.md",
            "inputs": ["model.als"],
            "expectations": [
                {
                    "text": "output exists",
                    "kind": "files_exist",
                    "paths": ["outputs/model.als"],
                }
            ],
        }
        validate_manifests(suite, {"cases": [case]}, sources)
        with self.assertRaisesRegex(RuntimeError, "Duplicate or invalid case id"):
            validate_manifests(
                suite,
                {"cases": [case, {**case, "name": "other"}]},
                sources,
            )
        with self.assertRaisesRegex(RuntimeError, "Unsafe input path"):
            validate_manifests(
                suite,
                {"cases": [{**case, "inputs": ["../secret.als"]}]},
                sources,
            )

    def test_manifest_validation_rejects_oracle_without_fixed_revision(self) -> None:
        suite = self.run_dir / "suite"
        (suite / "tasks").mkdir(parents=True)
        (suite / "tasks" / "case.md").write_text("task\n", encoding="utf-8")
        sources = {
            "sources": {
                "source": {
                    "repository": "https://example.invalid/repo.git",
                    "revision": "a" * 40,
                    "license": "MIT",
                    "provenance": "https://example.invalid/change",
                }
            }
        }
        case = {
            "id": 1,
            "name": "case",
            "cohort": "development",
            "source": "source",
            "task": "tasks/case.md",
            "inputs": ["model.als"],
            "fixed_outputs": ["model.als"],
            "expectations": [
                {"text": "matches", "kind": "fixed_outputs_match"}
            ],
        }
        with self.assertRaisesRegex(RuntimeError, "needs a fixed source revision"):
            validate_manifests(suite, {"cases": [case]}, sources)

    def test_output_symlink_is_rejected_as_invalid_run_artifact(self) -> None:
        target = self.run_dir / "target.txt"
        target.write_text("outside\n", encoding="utf-8")
        (self.run_dir / "outputs" / "answer.txt").symlink_to(target)
        self.assertEqual(
            ["output symlink is not allowed: answer.txt"],
            output_integrity_errors(self.run_dir / "outputs"),
        )
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "files_exist", "paths": ["outputs/answer.txt"]},
            {},
            {},
            self.jar,
        )
        self.assertFalse(passed)

    def test_skill_contamination_detects_hidden_answer_and_revision(self) -> None:
        skill = self.run_dir / "skill"
        skill.mkdir()
        skill_file = skill / "SKILL.md"
        skill_file.write_text("Use canonical_secret here.\n", encoding="utf-8")
        source = {
            "revision": "a" * 40,
            "fixed_revision": "b" * 40,
        }
        case = {
            "name": "held-out-case",
            "source": "source",
            "skill_forbidden_patterns": [r"canonical_secret"],
        }
        errors = skill_contamination_errors(skill, [case], {"source": source})
        self.assertEqual(1, len(errors))
        skill_file.write_text(f"Revision {'b' * 40}.\n", encoding="utf-8")
        errors = skill_contamination_errors(skill, [case], {"source": source})
        self.assertEqual(1, len(errors))

    def test_normalized_whitespace_match_accepts_formatting_but_rejects_token_change(self) -> None:
        output = self.run_dir / "outputs" / "model.als"
        output.write_text(
            "// retained explanation\nfun f : A -> B {\n  a -> b\n}\n",
            encoding="utf-8",
        )
        expectation = {"kind": "fixed_outputs_match_normalized_whitespace"}
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            expectation,
            {"model.als": b"fun f:A->B { a->b }\n"},
            {},
            self.jar,
        )
        self.assertTrue(passed)
        output.write_text("fun f : A -> B { a -> c }\n", encoding="utf-8")
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            expectation,
            {"model.als": b"fun f:A->B { a->b }\n"},
            {},
            self.jar,
        )
        self.assertFalse(passed)

    def test_javatypes_alpha_rename_accepts_arbitrary_name_and_rejects_extra_edit(self) -> None:
        original = """sig Assignment extends Statement {
  var: Variable,
  expr: Expr
  }
pred RuntimeTypesOK [s: State] {
  all var: s.vars |
    let v = s.holds [var] | HasType [v, var.declType]
  }
"""
        repaired = original.replace("var: Variable", "variable: Variable").replace(
            "all var: s.vars", "all item: s.vars"
        ).replace("s.holds [var]", "s.holds [item]").replace(
            "var.declType", "item.declType"
        )
        output = self.run_dir / "outputs" / "javatypes_soundness.als"
        output.write_text(repaired, encoding="utf-8")
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "javatypes_var_alpha_rename"},
            {},
            {"javatypes_soundness.als": original.encode()},
            self.jar,
        )
        self.assertTrue(passed)
        output.write_text(repaired.replace("expr: Expr", "expr: set Expr"), encoding="utf-8")
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "javatypes_var_alpha_rename"},
            {},
            {"javatypes_soundness.als": original.encode()},
            self.jar,
        )
        self.assertFalse(passed)

    def test_vulkan_fr_repair_accepts_relocation_but_rejects_missing_arm(self) -> None:
        original = """sig Exec {
  // From-read old explanation
  fr = (~rf . asmo) + ((stor[RFINIT]) . sloc . (stor[W])) - iden

  // Synchronizes
  sw = none

  locord = none
}
"""
        repaired = """sig Exec {
  // Synchronizes
  sw = none

  locord = none

  // From-read corrected explanation
  fr = (~rf . ((W -> W) & locord)) + (~rf . asmo) + ((stor[RFINIT]) . sloc . (stor[W])) - iden
}
"""
        output = self.run_dir / "outputs" / "spirv.als"
        output.write_text(repaired, encoding="utf-8")
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "vulkan_fr_repair"},
            {},
            {"spirv.als": original.encode()},
            self.jar,
        )
        self.assertTrue(passed)
        output.write_text(
            repaired.replace(
                "~rf . ((W -> W) & locord)", "~rf . locord . (stor[W])"
            ),
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "vulkan_fr_repair"},
            {},
            {"spirv.als": original.encode()},
            self.jar,
        )
        self.assertTrue(passed)
        output.write_text(
            repaired.replace(
                "(~rf . ((W -> W) & locord)) + (~rf . asmo)",
                "~rf . (asmo + (locord & (W -> W)))",
            ),
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "vulkan_fr_repair"},
            {},
            {"spirv.als": original.encode()},
            self.jar,
        )
        self.assertTrue(passed)
        output.write_text(repaired.replace(" + (~rf . asmo)", ""), encoding="utf-8")
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "vulkan_fr_repair"},
            {},
            {"spirv.als": original.encode()},
            self.jar,
        )
        self.assertFalse(passed)

        output.write_text(repaired.replace("sw = none", "sw = univ->univ"), encoding="utf-8")
        passed, evidence = grade_expectation(
            self.run_dir,
            {},
            {"kind": "vulkan_fr_repair"},
            {},
            {"spirv.als": original.encode()},
            self.jar,
        )
        self.assertFalse(passed)
        self.assertIn("outside", evidence)

    def test_mixedproxy_repair_accepts_equivalent_helper_placement(self) -> None:
        original = """fun sync : Op -> Op {
  release_sequence.^observation.acquire_sequence
}

fun release_sequence : Op -> Op {
  (WriteRelease <: optional[po_loc] :> Write) +
  (ReleaseFences <: ^po :> Write)
}

fun acquire_sequence : Op -> Op {
  (Read <: optional[po_loc] :> ReadAcquire)
}

fun observation : Op -> Op { none }
"""
        accepted = """fun sync : Op -> Op {
  strong[release_sequence.^observation.acquire_sequence]
}

fun release_sequence : Op -> Op {
  strong[WriteRelease <: optional[po_loc] :> Write] +
  strong[ReleaseFences <: ^po :> Write]
}

fun acquire_sequence : Op -> Op {
  strong[Read <: optional[po_loc] :> ReadAcquire] +
  strong[Read <: ^po :> AcquireFences]
}

fun observation : Op -> Op { none }
"""
        equivalent = """fun sync : Op -> Op {
  strong[release_sequence.^observation.acquire_sequence]
}

fun release_sequence : Op -> Op {
  (WriteRelease <: strong[optional[po_loc]] :> Write) +
  (ReleaseFences <: strong[^po] :> Write)
}

fun acquire_sequence : Op -> Op {
  (Read <: strong[optional[po_loc]] :> ReadAcquire) +
  (Read <: strong[^po] :> AcquireFences)
}

fun observation : Op -> Op { none }
"""
        union_wrapped = """fun sync : Op -> Op {
  strong[release_sequence.^observation.acquire_sequence]
}

fun release_sequence : Op -> Op {
  strong[
    (WriteRelease <: optional[po_loc] :> Write) +
    (ReleaseFences <: ^po :> Write)
  ]
}

fun acquire_sequence : Op -> Op {
  strong[
    (Read <: optional[po_loc] :> ReadAcquire) +
    (Read <: ^po :> AcquireFences)
  ]
}

fun observation : Op -> Op { none }
"""
        output = self.run_dir / "outputs" / "ptx.als"
        expectation = {"kind": "mixedproxy_release_acquire_repair"}
        for repair in (accepted, equivalent, union_wrapped):
            output.write_text(repair, encoding="utf-8")
            passed, _ = grade_expectation(
                self.run_dir,
                {},
                expectation,
                {},
                {"ptx.als": original.encode()},
                self.jar,
            )
            self.assertTrue(passed)

        output.write_text(
            accepted.replace(" +\n  strong[Read <: ^po :> AcquireFences]", ""),
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            expectation,
            {},
            {"ptx.als": original.encode()},
            self.jar,
        )
        self.assertFalse(passed)

        output.write_text(
            accepted.replace("fun observation : Op -> Op { none }", "fun observation : Op -> Op { univ->univ }"),
            encoding="utf-8",
        )
        passed, evidence = grade_expectation(
            self.run_dir,
            {},
            expectation,
            {},
            {"ptx.als": original.encode()},
            self.jar,
        )
        self.assertFalse(passed)
        self.assertIn("outside", evidence)

    def test_scroll_fifo_repair_accepts_indexed_and_subsequence_prefixes(self) -> None:
        indexed = """pred normal_batch_commit {
  all i, j : Int |
    (i >= 0 and i < j and j < #unfinalized_messages and
     unfinalized_messages[j].enforced_input.tx in c.diff.block_inputs.elems)
    implies unfinalized_messages[i].enforced_input.tx in c.diff.block_inputs.elems
  let consecutive_processed = max[{ i : Int |
    i >= 0 and i <= #unfinalized_messages and
    all j : Int | (j >= 0 and j < i) implies
      unfinalized_messages[j].enforced_input.tx in c.diff.block_inputs.elems
  }] | {
    ScrollL1.next_unfinalized_index' = ScrollL1.next_unfinalized_index.plus[consecutive_processed]
  }
}
"""
        subsequence = """pred normal_batch_commit {
  all qm : unfinalized_messages.elems | {
    qm.enforced_input.tx in c.diff.block_inputs.elems implies
      unfinalized_messages.subseq[0, unfinalized_messages.idxOf[qm]]
        .elems.enforced_input.tx in c.diff.block_inputs.elems
  }
  let processed_prefix = { qm : QueuedMessage |
    qm in unfinalized_messages.elems and
    qm.enforced_input.tx in c.diff.block_inputs.elems and
    unfinalized_messages.subseq[0, unfinalized_messages.idxOf[qm]]
      .elems.enforced_input.tx in c.diff.block_inputs.elems } | {
    ScrollL1.next_unfinalized_index' = ScrollL1.next_unfinalized_index.plus[#processed_prefix]
  }
}
"""
        indexed_prefix = """pred normal_batch_commit {
  all i : unfinalized_messages.inds | {
    unfinalized_messages[i].enforced_input.tx in c.diff.block_inputs.elems implies
      all j : unfinalized_messages.inds | j < i implies
        unfinalized_messages[j].enforced_input.tx in c.diff.block_inputs.elems
  }
  let processed_prefix = { i : unfinalized_messages.inds |
    all j : unfinalized_messages.inds | j <= i implies
      unfinalized_messages[j].enforced_input.tx in c.diff.block_inputs.elems } | {
    ScrollL1.next_unfinalized_index' = ScrollL1.next_unfinalized_index.plus[#processed_prefix]
  }
}
"""
        output = self.run_dir / "outputs" / "scroll_dynamics.als"
        for repair in (indexed, subsequence, indexed_prefix):
            output.write_text(repair, encoding="utf-8")
            for obligation in ("fifo_order", "prefix_advance"):
                passed, _ = grade_expectation(
                    self.run_dir,
                    {},
                    {"kind": "scroll_fifo_repair", "obligation": obligation},
                    {},
                    {},
                    self.jar,
                )
                self.assertTrue(passed)

        output.write_text(
            subsequence.replace(".plus[#processed_prefix]", ".plus[#unfinalized_messages]"),
            encoding="utf-8",
        )
        passed, _ = grade_expectation(
            self.run_dir,
            {},
            {"kind": "scroll_fifo_repair", "obligation": "prefix_advance"},
            {},
            {},
            self.jar,
        )
        self.assertFalse(passed)

        constrained_set = """pred normal_batch_commit {
  let processed_enforced = { qm : QueuedMessage |
    qm in unfinalized_messages.elems and
    qm.enforced_input.tx in c.diff.block_inputs.elems } | {
    all qm : processed_enforced | {
      all previous : QueuedMessage |
        previous in unfinalized_messages.elems and
        unfinalized_messages.idxOf[previous] < unfinalized_messages.idxOf[qm] implies
        previous.enforced_input.tx in c.diff.block_inputs.elems
    }
    ScrollL1.next_unfinalized_index' = ScrollL1.next_unfinalized_index.plus[#processed_enforced]
  }
}
"""
        output.write_text(constrained_set, encoding="utf-8")
        for obligation in ("fifo_order", "prefix_advance", "non_arbitrary_count"):
            passed, _ = grade_expectation(
                self.run_dir,
                {},
                {"kind": "scroll_fifo_repair", "obligation": obligation},
                {},
                {},
                self.jar,
            )
            self.assertTrue(passed)


if __name__ == "__main__":
    unittest.main()
