# Alloy 6 Agent Skill

[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-compatible-111827)](https://agentskills.io/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A portable AI-agent skill for designing, reviewing, debugging, migrating, explaining, and verifying [Alloy 6](https://alloytools.org/) models.

## Install

Install in the current project with the [Skills CLI](https://skills.sh/):

```sh
npx skills add LabLambWorks/alloy6-skill --skill alloy6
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
- Alloy Analyzer GUI and Alloy 6.2.0 command-line workflows.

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
│   └── temporal-capability.als
└── references/
    ├── analysis-debugging.md
    ├── legacy-migration.md
    ├── relational-modeling.md
    ├── security-modeling.md
    ├── sources.md
    └── temporal-modeling.md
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

## Sources

The skill synthesizes the [Alloy documentation](https://alloytools.org/documentation.html), [Alloy day course](https://alloytools.org/tutorials/day-course/), [Practical Alloy](https://practicalalloy.github.io/), and the official [simple web-attack model](https://alloytools.org/models/simple-webattack.html). Detailed provenance and topic routing live in [`references/sources.md`](skills/alloy6/references/sources.md).

## Contributing

Issues and pull requests are welcome. Keep changes bounded, executable where possible, and explicit about the Alloy version, scopes, temporal horizon, and observed results.

## License

[MIT](LICENSE) © 2026 LabLambWorks
