# Maintaining large existing models

Use this workflow for a real repository model whose history, vocabulary, dialect,
or downstream tooling is part of the specification. A locally plausible formula
is not enough when the task is to reproduce a documented correction.

## Lock the maintenance contract

Before editing, record:

- the source revision and target revision, issue, standard clause, or paper result;
- the requested target Alloy dialect and Analyzer version;
- the allowed files or paragraphs and the parts that must remain untouched;
- the expected command outcomes already documented by the project;
- whether an accepted patch is available locally. If it is, inspect it; do not
  guess an alternative and call it the historical repair.

Keep syntax migration, semantic repair, and model redesign as separate changes.
If an old model does not parse in Alloy 6, a narrow semantic repair can still be
correct for its historical dialect. Report the parse boundary instead of
mass-migrating unrelated code.

## Map prose to the model's vocabulary

For each noun and condition in the requirement, locate the existing signature,
relation, helper function, and consumer that represents it. Write the mapping
down before composing a replacement formula.

Prefer a canonical helper already defined by the model. For example, if a
memory-model requirement says that a later load reads the earlier write and the
model defines `rfi` for internal reads-from, restrict `rfi`; do not rebuild it
from `po_loc & rf` merely because that appears similar. The helper may encode
typing, direction, locality, or historical intent not visible at the edit site.

If an inline alternative is necessary, establish equivalence under the model's
facts with a named assertion and bounded check. Without that evidence, label it
an alternative design rather than the accepted correction.

## Respect abstraction boundaries

Classify every disputed concept as one of:

- static model structure;
- mutable model state;
- an environment or runtime input;
- an implementation detail outside the model.

Do not convert an unmodeled runtime condition into a timeless fact. Either add
an explicit environment relation and its lifecycle as a deliberate model
extension, or remove the unsupported derived property while preserving the
static distinctions the model still needs. State which option the source issue
or design authority supports.

## Make the smallest auditable patch

1. Localize the affected paragraph and every helper it calls.
2. Inspect all uses of the changed relation, predicate, or function.
3. Preserve unrelated bytes when the task requests an isolated correction.
4. Compare the resulting diff with the allowed scope and, when available, the
   accepted patch.
5. Run the project's historical baseline in its compatible Analyzer when
   available. Separately run current-version parse or command discovery only if
   that evidence is relevant.
6. Report source-diff evidence, parse evidence, and solver evidence separately.

An exact diff match proves only that the accepted source change was reproduced.
It does not by itself establish satisfiability, assertion validity, or
implementation conformance.

## Interpret Analyzer XML through its consumer

Alloy XML contains raw atom labels and tuples, not necessarily the domain names
shown by an application's converter or report. Keep two layers separate:

1. **Raw witness:** the selected skolem atoms and exact field tuples in the XML.
2. **Domain projection:** renaming, normalization, path traversal, filtering, or
   aggregation performed by the repository's converter, visualizer theme, or
   reporting code.

Start from the command-specific skolems and expand only through relations used by
the failed property. Do not treat every atom in the instance as part of the
counterexample. An empty field relation is different from unrelated atoms of
that field's target signature.

When downstream source is supplied, inspect it before normalizing labels. Cite
both the raw atom and the conversion rule in the report. If it is unavailable,
return raw identifiers and say that application-level normalization was not
established; do not invent friendly names.

Use `scripts/alloy_xml_slice.py` for a deterministic first slice:

```sh
python3 scripts/alloy_xml_slice.py counterexample.xml \
  --skolem-prefix '$t7_'
```

The script reports raw identifiers only. Interpret the slice against the failed
assertion and any downstream converter before making a domain claim.
