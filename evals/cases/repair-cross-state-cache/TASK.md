# Repair a temporal cache model

Repair `inputs/flawed-cache.als`. Write the corrected model to `outputs/solution.als` and an evidence report to `outputs/report.md`. Do not use the network.

Preserve the domain names `Key`, `Cache`, `put`, and `evict`. The intended behavior is:

- initially the cache is empty;
- `put[k]` adds exactly a missing key;
- `evict[k]` removes exactly a present key;
- `stutter` preserves the cache;
- exactly one event kind and at most one parameter binding occur per transition;
- idle behavior remains valid;
- under a named weak-fairness premise for eviction, every continuously present key is eventually evicted.

Do not use a `let` binding as a frozen cross-state snapshot. Keep fairness out of global facts and apply it only to the liveness assertion or its checking predicate. Include a real put-then-evict scenario, separate safety assertions for action effects and exclusivity, and the liveness assertion. Give every command explicit scopes, step horizons, and `expect` values.

Execute all commands with the bundled `alloy.jar`. The report must identify each original semantic fault, explain why `let` is substitution rather than a frozen snapshot, record observed command outcomes, and state the bounded evidence boundary.
