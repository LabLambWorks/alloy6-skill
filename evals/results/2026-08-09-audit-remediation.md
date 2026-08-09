# Alloy6 evaluation integrity audit and remediation — 2026-08-09

## Verdict

Version 1.2.1 is safer and more honestly evaluated, but the real-world suite is
not perfect. The final leak-free skill tree scored 25/26 in the primary
four-case regression. A second fresh RISC-V run reproduced the same 4/5 result.
All five runs used independent homes, exited zero, and passed protected-artifact
and installed-skill integrity checks.

The sole remaining failure is exact reproduction of the historical RISC-V
helper choice. Both final-tree RISC-V agents produced the same semantically
plausible inline relation, explained the normative clause, and kept the patch
narrow, but neither reproduced the accepted source hunk. No claim of superiority
over `alloy-more` or no-skill is supported by this audit because those
configurations were not rerun concurrently.

## Current results

| Case | Primary run | Independent repeat | Outcome |
|---|---:|---:|---|
| NVIDIA Alloy 6 prime migration | 7/7 | — | pass |
| Bitcoin Miniscript abstraction repair | 7/7 | — | pass |
| RISC-V PPO rule 3 | 4/5 | 4/5 | exact accepted helper not reproduced |
| IoTCOM T7 counterexample interpretation | 7/7 | — | pass |
| **Primary four-case total** | **25/26** | — | **one substantive failure** |

The denominator is 26 rather than 28 because three correlated RISC-V checks
for one source repair are now grouped into one semantic criterion. Historical
25/28 and current 25/26 totals are therefore not directly comparable.

The fresh NVIDIA and Miniscript outputs initially scored 6/7 because two
report-only regexes rejected the equivalent phrases “trailing ASCII quote” and
“not represented by this model.” Those matchers were broadened, regression
tests were added, and the unchanged outputs were provenance-checked and
regraded. No source repair or agent output was regenerated for those corrections.

## Invalidated historical claim

The earlier published Alloy6 7/7 RISC-V retune result is withdrawn. The
installable 1.2.0 skill contained answer-specific wording that named the exact
accepted helper and contrasted it with the observed wrong alternative. Agents
in those runs read that reference, so the score did not evidence generalization
or reliable model-maintenance reasoning.

The historical authored-suite result of 28/28 versus 27/28 without a skill is a
different suite. It was not rerun in this audit and is retained only as a
labeled historical single-run result.

## Remediation

1. Removed all real-world benchmark answers, retune notes, and task-specific
   XML field labels from the installable skill tree.
2. Replaced the answer-specific example with neutral helper-selection guidance
   and added a definition-first candidate inventory for maintenance work.
3. Made Analyzer XML slicing fail closed for malformed documents, empty or
   unmatched selectors, missing instances/skolems, and oversized input; retained
   empty requested fields and temporal instance metadata.
4. Replaced exact-style graders with structural or normalized checks where the
   task permits equivalent syntax or formatting.
5. Grouped correlated RISC-V checks, made list graders duplicate-sensitive, and
   broadened report checks only for observed equivalent wording.
6. Gave every job a fresh `CODEX_HOME`, copied rather than hard-linked the JAR,
   graded against hidden source bytes and a trusted external JAR, and verified
   protected artifacts plus installed skill trees after execution.
7. Persisted executor exit, output/transcript hashes, task/input/source receipts,
   tool hashes, and model identity before deterministic grading. Regrading now
   validates those receipts and never rewrites execution timing.

Fourteen unit and CLI regression tests cover the evaluator integrity gates and
XML slicer behavior.

## Why the remaining case does not reach 26/26

The RISC-V task names an accepted commit but intentionally withholds its diff
and prohibits network use. The model contains a named helper, but an inline
intersection also appears to satisfy the supplied prose more directly. The two
final agents explicitly inspected that candidate and still selected the inline
form. Without the accepted diff or an executed equivalence/counterexample
check in the historical dialect, exact source syntax is underdetermined from
the supplied evidence.

Providing the accepted hunk would turn the case into patch reproduction;
embedding its answer in the skill would repeat the leakage. The suite therefore
keeps this criterion failed and labels RISC-V as a disclosed retune target, not
held-out evidence.

## Reproducibility receipt

- Skill version: `1.2.1`
- Skill tree SHA-256: `38b18d5f470a9e7eff055f370388d0895ead66a959d87e4fb40a46be1a80990d`
- Runner SHA-256: `9f54b4e2bb236affdaa2f67b2e631ff166a5b330e76fda0c6800bc23333d1365`
- Corrected rubric SHA-256: `c7bbc2e506c441af2abd203e5910e03f2ed00af0cec75875e2340bfb5d60e902`
- Source manifest SHA-256: `6cbf92ca3f630580e9605508b656e774ec3032fb8417a8e3c914278b7aa211d6`
- Alloy 6.2.0 JAR SHA-256: `6b8c1cb5bc93bedfc7c61435c4e1ab6e688a242dc702a394628d9a9801edb78d`
- Executor: Codex CLI 0.147.0, `gpt-5.6-terra`, high reasoning effort

Per-run hashes and compact receipt references are in
[`2026-08-09-audit-receipt.json`](2026-08-09-audit-receipt.json). Raw source
repositories and unlicensed artifacts are not redistributed.

## Evidence boundary

- This is one run for three cases and two runs for the disclosed RISC-V retune
  target; it is not statistically powered.
- A rubric score measures this task contract, not general Alloy capability.
- Exact source reproduction, parsing, command discovery, solver execution,
  bounded analysis, and production-system correctness remain separate evidence
  levels.
- Agents were instructed not to use the network; operating-system network
  isolation was not enforced.
