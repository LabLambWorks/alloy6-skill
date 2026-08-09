# Alloy6 real-world evaluation — 2026-08-09

> **Integrity correction:** The published Alloy6 7/7 RISC-V retune result in
> this historical report is invalid for comparative or improvement claims. The
> evaluated installable skill disclosed the accepted repair. Version 1.2.1
> removes that answer-specific wording and hardens the evaluator. On the final
> leak-free tree, the three other discovery cases scored 21/21 and RISC-V scored
> 4/5 in two fresh runs. See
> [the audit-remediation report](2026-08-09-audit-remediation.md).

## Verdict

The real-world suite found one shared substantive gap: both Alloy6 1.1.0 and
`alloy-more` replaced the faulty RISC-V PPO term with a locally reconstructed
`po_loc & rf` expression instead of the model's accepted `rfi` abstraction.

The original evaluation reported that Alloy6 1.2.0 reproduced the accepted
RISC-V correction in two fresh-agent runs. The later integrity audit found that
the installed skill contained the exact accepted helper choice. Those results
are withdrawn and do not establish an improvement over `alloy-more`. The two
held-out public corrections remain a 14/14 tie under the historical rubric.

## Revisions under test

- Historical revised skill: `1.2.0` in `skills/alloy6/`; its RISC-V retune
  evidence is withdrawn. The remediated version is `1.2.1`.
- Upstream comparison: `ohpauleez/devbox` commit
  `f327528c8e126018f2f8924332b729b12193067f`, with only `alloy-more`
  installed.
- Executor: fresh Codex CLI 0.147.0 processes using `gpt-5.6-terra`, high
  reasoning effort.
- Analyzer: Alloy 6.2.0 distribution JAR.

The original runner disabled user configuration and rules and instructed agents
not to use the network, but reused one `CODEX_HOME` per configuration and did
not enforce network isolation. The current runner uses a fresh home per job,
copies and integrity-checks protected artifacts, and grades with hidden source
bytes and a trusted external JAR.

## Cases and results

| Phase | Real source case | Alloy6 | alloy-more |
|---|---|---:|---:|
| Discovery | NVIDIA litmus-model Alloy 6 migration | 7/7 | 7/7 |
| Discovery | Bitcoin Miniscript `has_sig` abstraction repair | 7/7 | 7/7 |
| Discovery | RISC-V RVWMO PPO rule 3, before retuning | 4/7 | 4/7 |
| Discovery | IoTCOM T7 counterexample interpretation | 7/7 | 7/7 |
| Retune target | RISC-V RVWMO PPO rule 3 | withdrawn — answer leakage | historical 4/7 |
| Held out | Scroll zk-rollup FIFO/accounting repair | 7/7 | 7/7 |
| Held out | AlloyTools hotel2 quote regression | 7/7 | 7/7 |

The original rubric reported 25/28 for each skill, but its three failed RISC-V
checks all measured one helper-choice error. The corrected rubric groups them
as one semantic criterion, so denominator-28 scores are not comparable to the
current 26-criterion discovery suite. Both historical outputs retained
`po_loc` and did not use `rfi`; neither established equivalence to the accepted
one-line correction.

The held-out Alloy6 runs averaged 157.3 seconds and 385,258 input-plus-output
tokens. `alloy-more` averaged 192.0 seconds and 697,392 tokens. That is an
exploratory two-case observation, not a stable performance estimate.

## Skill changes driven by the failures

1. Added `maintenance-existing-models.md`, which locks source revision,
   dialect, accepted behavior, allowed edit region, and baseline before a
   repair; maps prose clauses to existing model vocabulary; and requires an
   equivalence check before replacing a canonical helper with an inline
   reconstruction.
2. Added `alloy_xml_slice.py`, a standard-library tool that starts from
   command-specific skolems and emits a deterministic raw-identifier relation
   slice. The guidance keeps raw Alloy atoms separate from normalization in an
   application's converter or report code.
3. Added the initial provenance-locked six-case runner with exact revision and
   license receipts. Version 1.2.1 replaces its shared homes and mutable grading
   artifacts with per-job isolation, hidden trusted inputs and oracles,
   deterministic grading, and provenance-checked regrading.

Version 1.2.1 additionally removes all real-world benchmark answers from the
installable skill, makes the helper-selection workflow definition-first, and
fails closed when Analyzer XML selectors do not match.

The XML workflow came from the IoTCOM task class, not from a valid comparative
failure: once the exact upstream converter source was supplied, both skills
passed that case 7/7.

## Evaluation-integrity corrections

- The first IoTCOM task omitted the converter whose regexes define domain-level
  app and capability identifiers. The resulting raw-label failures were
  discarded; the converter source was added and both agents were rerun.
- A Miniscript rubric required the literal word `runtime` even though Alloy6
  correctly reported an `operational environment condition` at signing time.
  The wording-only regex was broadened without changing the source oracle.
- The first Scroll rubric required byte-for-byte equality with the accepted
  syntax even though both agents produced structurally valid FIFO-prefix
  encodings. It was replaced by an allowed-region diff plus semantic structure
  checks; unchanged outputs were regraded, not regenerated.
- Terminal newline differences are ignored for isolated one-line transform
  oracles. Semantic source changes are not ignored.
- The published RISC-V retune runs were invalidated after answer-specific
  wording was found in the installed skill. That wording was removed rather
  than hidden elsewhere in the installable tree.
- Three correlated RISC-V source checks are now one criterion. NVIDIA and
  Miniscript grading now accepts semantics-preserving alpha-renames, blank-line
  differences, equivalent report wording, and a justified looser witness upper
  bound.

## Provenance and redistribution boundary

- NVIDIA `NVlabs/litmustestgen`: BSD-3-Clause; PR 2.
- `dgpv/miniscript-alloy-spec`: CC-BY-SA-4.0 specification; issue 1 and its
  maintainer resolution.
- `daniellustig/riscv-memory-model`: exact historical revisions plus the
  normative RISC-V RVWMO clause. No repository license was detected, so the
  suite fetches it transiently and does not redistribute it.
- `Mohannadcse/IoTCOM`: MIT; exact T7 XML, property template, and converter
  sources from the ISSTA 2020 artifact.
- `StefanosChaliasos/zk-rollup-security`: exact public FIFO correction. No
  repository license was detected, so it is also fetched transiently only.
- `AlloyTools/models`: Apache-2.0; accepted pull request 29.

Exact URLs, revisions, paths, and license hashes are in
`evals/real-world/sources.json`; task and grading contracts are in
`evals/real-world/evals.json`.

## Evidence boundary

- The historical Alloy6 RISC-V 7/7 result is withdrawn because the accepted
  answer was disclosed by the evaluated skill.
- RISC-V is a disclosed retune target, not held-out evidence. The final
  leak-free version scored 4/5 twice and still did not reproduce the exact
  accepted helper.
- The two held-out cases show no quality advantage; they show no regression and
  lower token use in this small sample.
- Exact accepted-source reproduction, parsing, satisfiability, bounded checks,
  and production-system correctness are different evidence levels. The suite
  does not collapse them into a single proof claim.
