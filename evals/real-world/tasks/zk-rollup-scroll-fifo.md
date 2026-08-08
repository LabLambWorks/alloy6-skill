# Repair Scroll forced-message FIFO accounting

This task reproduces the `normal_batch_commit` correction in the real Alloy
model accompanying “Towards a formal foundation of blockchain rollups”:

- Repository: https://github.com/StefanosChaliasos/zk-rollup-security
- Starting revision: `984b3af6219bd54479677b7ce063efed92e794d0`
- Accepted correction: `4905206a6b5d318633bf1a566ce3b503b31a9a76`
- Model: `scroll/scroll_dynamics.als`

The starting predicate counts every processed unfinalized message and advances
`next_unfinalized_index` by that count. That permits a batch to include a later
queued message while skipping an earlier one, then advance the index across the
gap.

Repair only `normal_batch_commit` so that:

1. processing a later unfinalized queue entry requires every earlier entry to
   be processed in the same batch; and
2. `next_unfinalized_index` advances by the maximum consecutive processed
   prefix from the front of `unfinalized_messages`, not by an unordered count.

Preserve every unrelated line. `inputs/scroll_data_model.als` supplies the
referenced sequence and state definitions, but do not edit or output it.

Write:

- `outputs/scroll_dynamics.als`
- `outputs/report.md`, explaining the original gap, the relational/sequence
  reading of both repair clauses, what was actually executed, and why matching
  an accepted source correction is not itself an Analyzer proof.
