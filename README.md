# Alloy 6 Agent Skill

[![skills.sh](https://skills.sh/b/lablambworks/alloy6-skill)](https://skills.sh/lablambworks/alloy6-skill)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A portable AI-agent skill for designing, reviewing, debugging, migrating, explaining, and verifying [Alloy 6](https://alloytools.org/) models.

## Install

Install in the current project with the [Skills CLI](https://skills.sh/):

```sh
npx skills add LabLambWorks/alloy6-skill
```

Target particular agents when needed:

```sh
npx skills add LabLambWorks/alloy6-skill --skill alloy6 \
  --agent codex \
  --agent claude-code \
  --agent cursor \
  --agent gemini-cli
```

Add `--global` for a user-level installation, `--copy` when an agent does not reliably follow symlinks, or `--yes` for a non-interactive install. Inspect the package first with:

```sh
npx skills add LabLambWorks/alloy6-skill --list
```

## What it helps with

- Structural and relational modeling with intentional multiplicities.
- Native Alloy 6 temporal models using `var`, actions, frames, traces, and temporal operators.
- Assertions, scopes, witnesses, counterexamples, vacuity checks, and honest evidence reports.
- Authentication, authorization, capability, protocol, and attacker models.
- Deliberate migration from explicit `State`/`Time` idioms used by older Alloy models.
- Narrow maintenance of large historical models against issues, standards, papers, and accepted patches.
- Analyzer XML witness slicing with raw-atom versus application-identifier traceability.
- Alloy Analyzer GUI and Alloy 6.2.0 command-line workflows.
- Literate Alloy in Markdown, event depiction, message-identity trade-offs, and cross-state temporal pitfalls.

## Example requests

```text
Model this access-control policy in Alloy 6 and check for privilege escalation.

Review session.als for missing frame conditions and vacuous assertions.

Migrate this ordered-State Alloy 4 model to native Alloy 6 temporal syntax.

Explain the first counterexample as a state-by-state trace without overclaiming proof.
```

The skill treats Analyzer results as evidence within explicit structural scopes and temporal horizons. It does not describe an ordinary bounded check as an unbounded proof.

## Repository structure

```text
skills/alloy6/
├── SKILL.md
├── examples/
│   ├── structural-access.als
│   ├── temporal-capability.als
│   └── protocol-events.als
├── references/
│   ├── analysis-debugging.md
│   ├── legacy-migration.md
│   ├── maintenance-existing-models.md
│   ├── relational-modeling.md
│   ├── security-modeling.md
│   ├── sources.md
│   └── temporal-modeling.md
└── scripts/
    ├── alloy_xml_slice.py
    └── test_alloy_xml_slice.py
```

The repository keeps one canonical portable copy at `skills/alloy6/`. The Skills CLI maps it to `.agents/skills/alloy6/` or another agent-specific location during installation. For a manual universal project install, copy `skills/alloy6/` to `.agents/skills/alloy6/` in the target project.

## Requirements

The written guidance works with any Agent Skills-compatible AI agent. Executing `.als` models requires Java plus the Alloy 6 distribution JAR, or the Alloy Analyzer desktop application.

## Validate

Validate the package against the reference Agent Skills implementation:

```sh
uvx --from 'git+https://github.com/agentskills/agentskills#subdirectory=skills-ref' \
  skills-ref validate skills/alloy6
```

Confirm Skills CLI discovery:

```sh
npx skills add . --list
```

The bundled examples contain explicit expected outcomes and can be used as fail-closed Alloy Analyzer smoke tests.

## Evaluation

The repository includes authored stress cases plus a provenance-locked real-world suite under [`evals/`](evals/). The real-world cases fetch exact public revisions and use accepted fixes, normative text, or actual Analyzer artifacts rather than invented defects.

The 2026-08-09 evaluation and integrity audit found:

- The historical authored suite scored Alloy6 28/28 versus 27/28 without a skill. It was not rerun during the later integrity audit.
- Historical single-run routing comparisons scored Alloy6 21/21 versus 18/21 when the two upstream skills were installed for automatic routing; forcing both upstream skills to load produced a 21/21 tie.
- The original real-world discovery rubric reported 25/28 for both Alloy6 and `alloy-more`, but three failed RISC-V checks represented one repair error rather than three independent failures.
- The later published 7/7 Alloy6 RISC-V retune result is withdrawn: the evaluated installable skill disclosed the accepted repair. Version 1.2.1 removes that leakage.
- On the final leak-free 1.2.1 tree, NVIDIA, Miniscript, and IoTCOM scored 21/21. RISC-V scored 4/5 in two fresh runs, missing only exact reproduction of the accepted historical helper. The primary four-case total is therefore 25/26, with zero invalid runs.

These are controlled early results, not a statistically powered benchmark or a claim that Alloy6 is universally better. See the [authored-case report](evals/results/2026-08-09.md), [historical real-world report](evals/results/2026-08-09-real-world.md), and [integrity-audit report](evals/results/2026-08-09-audit-remediation.md) for provenance and the exact evidence boundary.

## Sources

The skill synthesizes the [Alloy documentation](https://alloytools.org/documentation.html), [Alloy day course](https://alloytools.org/tutorials/day-course/), [Practical Alloy](https://practicalalloy.github.io/), the official [simple web-attack model](https://alloytools.org/models/simple-webattack.html), and independently rewritten ideas from Paul deGrandis's community Alloy skills. Detailed provenance and topic routing live in [`references/sources.md`](skills/alloy6/references/sources.md).

## Contributing

Issues and pull requests are welcome. Keep changes bounded, executable where possible, and explicit about the Alloy version, scopes, temporal horizon, and observed results.

## License

[MIT](LICENSE) © 2026 LabLambWorks
