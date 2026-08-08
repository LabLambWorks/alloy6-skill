# Resolve the Bitcoin Miniscript `has_sig` modeling defect

This task reproduces the real defect reported as
`dgpv/miniscript-alloy-spec` issue 1:

- Repository: https://github.com/dgpv/miniscript-alloy-spec
- Issue: https://github.com/dgpv/miniscript-alloy-spec/issues/1
- Starting revision: `2c4e286f21c90281015a893c19e9c2750b26bc27`

The issue reports that `has_sig` is incorrectly specified. In particular,
`Pk` and `PkH` do not always have a signature when they are dissatisfied. The
maintainer further established that `has_sig` depends on concrete private-key
availability at signing time, while the model is intended to express static
Miniscript properties.

Repair the model at the correct abstraction boundary. Do not invent private-key
availability assumptions or silently turn the desired behavior into a fact.
This is an Alloy 4-era model; preserve its dialect and do not combine the
semantic repair with an unrelated Alloy 6 migration.

Write:

- `outputs/miniscript.als`
- `outputs/report.md`, explaining the model-boundary decision, what was removed
  or retained, affected witness scopes, what was and was not executed, and the
  remaining verification boundary.

The bundled JAR is Alloy 6.2.0. If the historical dialect prevents execution,
report that explicitly instead of rewriting unrelated constructs.
