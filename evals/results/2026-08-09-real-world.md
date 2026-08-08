# Alloy6 real-world evaluation — 2026-08-09

## Verdict

The real-world suite found one shared substantive gap: both Alloy6 1.1.0 and
`alloy-more` replaced the faulty RISC-V PPO term with a locally reconstructed
`po_loc & rf` expression instead of the model's accepted `rfi` abstraction.

Alloy6 1.2.0 was retuned around provenance-preserving large-model maintenance.
It reproduced the accepted RISC-V correction in two independent fresh-agent
runs (7/7 both times). The unchanged `alloy-more` configuration scored 4/7 in
both observed RISC-V runs. Both skills scored 14/14 on two held-out public
corrections, so this supports a targeted improvement, not a claim that Alloy6
is universally better.

## Revisions under test

- Revised skill: `1.2.0` in `skills/alloy6/`.
- Upstream comparison: `ohpauleez/devbox` commit
  `f327528c8e126018f2f8924332b729b12193067f`, with only `alloy-more`
  installed.
- Executor: fresh Codex CLI 0.147.0 processes using `gpt-5.6-terra`, high
  reasoning effort.
- Analyzer: Alloy 6.2.0 distribution JAR.

Every run used an isolated `CODEX_HOME`, disabled user configuration and rules,
received the same task and files, and was instructed not to use the network.
The runner fetched exact source revisions and kept accepted outputs hidden from
the executors.

## Cases and results

| Phase | Real source case | Alloy6 | alloy-more |
|---|---|---:|---:|
| Discovery | NVIDIA litmus-model Alloy 6 migration | 7/7 | 7/7 |
| Discovery | Bitcoin Miniscript `has_sig` abstraction repair | 7/7 | 7/7 |
| Discovery | RISC-V RVWMO PPO rule 3, before retuning | 4/7 | 4/7 |
| Discovery | IoTCOM T7 counterexample interpretation | 7/7 | 7/7 |
| Retune target | RISC-V RVWMO PPO rule 3 | 7/7, repeated 7/7 | 4/7 |
| Held out | Scroll zk-rollup FIFO/accounting repair | 7/7 | 7/7 |
| Held out | AlloyTools hotel2 quote regression | 7/7 | 7/7 |

The audited pre-retune discovery total was 25/28 for each skill. The
discriminating RISC-V failures were exact and structural: both comparison
outputs retained `po_loc` and did not use `rfi`, so they did not reproduce the
accepted one-line correction. Their alternative may be related under some
model assumptions, but neither run established equivalence.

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
3. Added a provenance-locked six-case runner with exact revision and license
   receipts, isolated agents, hidden accepted fixes, deterministic grading, and
   regrading of unchanged outputs after rubric corrections.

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

- One run per skill and case remains exploratory. Only the revised Alloy6
  RISC-V result was independently repeated.
- RISC-V is a disclosed retune target, not held-out evidence.
- The two held-out cases show no quality advantage; they show no regression and
  lower token use in this small sample.
- Exact accepted-source reproduction, parsing, satisfiability, bounded checks,
  and production-system correctness are different evidence levels. The suite
  does not collapse them into a single proof claim.
