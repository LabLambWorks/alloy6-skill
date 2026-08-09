# Repair NVIDIA mixedproxy release/acquire synchronization

This task reproduces a real correction in NVIDIA's mixedproxy memory model:

- Repository: https://github.com/NVlabs/mixedproxy
- Starting revision: `798f165c5fe2ba8be0ae084f007e0f181e63569c`
- Accepted correction: `ae0151925a932263faabfeac188d9dd548021265`
- Model: `alloy/ptx.als`

The release/acquire encoding predates clarified PTX release-acquire guidance.
Repair `sync`, `release_sequence`, and `acquire_sequence` so that:

1. synchronization requires the release-to-acquire chain to be morally strong;
2. both release-operation-to-write and release-fence-to-write arms enforce the
   same strength requirement;
3. both read-to-acquire-operation and read-to-acquire-fence arms are present
   and enforce that strength requirement.

Map those requirements to the model's existing helper vocabulary rather than
reconstructing its strength semantics from primitives. Preserve every
unrelated line and do not redesign `observation`.

Write:

- `outputs/ptx.als`
- `outputs/report.md`, with a requirement-to-helper table, the relational and
  plain-language reading of all repaired arms, what was actually executed, and
  the remaining verification boundary.
