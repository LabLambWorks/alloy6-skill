# Repair Vulkan from-read ordering for mixed atomicity

This task reproduces the accepted fix for KhronosGroup/Vulkan-MemoryModel
issue 36 and pull request 37:

- Repository: https://github.com/KhronosGroup/Vulkan-MemoryModel
- Starting revision: `66c31d9cfcc03b1f5231779fbf3c42dc983b62e2`
- Accepted correction: `2f2bc5f32ec261d5efde53ac01b0207e9eb08603`
- Model: `alloy/spirv.als`

The existing `fr` (from-read/reads-before) relation handles atomic
modification order and reads from initialization, but misses a mixed-atomicity
case. A read that reads from a write must also be ordered before a later write
when those two writes are ordered by the model's same-location ordering.

Repair the `fr` definition using the model's existing relational vocabulary.
Preserve its atomic-modification-order and reads-from-initialization arms, and
preserve every unrelated model constraint. The accepted commit also added
external regression tests, but this task changes and outputs only the Alloy
model.

Write:

- `outputs/spirv.als`
- `outputs/report.md`, mapping each `fr` arm to its source/target event types,
  explaining the mixed-atomicity omission, recording what Analyzer command
  discovery or execution was actually performed, and stating the bounded
  evidence boundary.
