# Repair the RFC 7617 BasicAuth Challenge containment fact

This task reproduces a real AlloyTools model correction:

- Repository: https://github.com/AlloyTools/models
- Starting revision: `969f5f809c33c5f70e10b2aae1c747f6a10eac86`
- Accepted correction: `831942c1275da120356ae4ea51ac8cea21510180`
- Model: `ietf-rfcs/rfc7617-BasicAuth/basic-auth.als`

Alloy 5.1 warned that one subset test in `fact fixup` was redundant because its
left and right expressions were always disjoint: it constrained `Challenge`
atoms through the relation that contains `Credentials`. Repair that one fact by
mapping `Challenge` to the response-header structure that actually owns
challenges. Preserve the neighboring containment facts and every unrelated
byte.

This is a historical Alloy model. Keep the narrow semantic repair separate
from any syntax migration.

Write:

- `outputs/basic-auth.als`
- `outputs/report.md`, explaining the incompatible endpoint types, the correct
  ownership path through response authentication headers, what was and was not
  executed, and the evidence boundary.
