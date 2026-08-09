# Migrate the AlloyTools Java type-soundness model past the `var` keyword

This task reproduces the accepted Alloy 6 compatibility correction for
AlloyTools/models issue 20 and pull request 24:

- Repository: https://github.com/AlloyTools/models
- Starting revision: `92096baf4621cf4aa8cf446b22259f1da3953d31`
- Accepted correction: `f33eaa6193956d10b2c220fa7a6fec46694e67c2`
- Model: `models/java/javatypes_soundness.als`

The previous compatibility pass fixed legacy prime-suffixed identifiers, but
the model still uses Alloy 6's reserved `var` keyword as an ordinary field name
and as a quantified variable. Apply only semantics-preserving alpha renames to
those identifiers and all of their bound references. Do not introduce mutable
state, alter the type-soundness formulas, change scopes, or perform unrelated
style cleanup.

Use the bundled Alloy 6.2.0 JAR to discover the repaired model's commands.

Write:

- `outputs/javatypes_soundness.als`
- `outputs/report.md`, identifying each reserved-keyword binding and reference,
  reporting exact command-discovery or execution evidence, and stating why the
  result establishes compatibility only within the checks actually run.
