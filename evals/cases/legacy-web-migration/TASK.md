# Migrate a legacy web-attack model

Migrate `inputs/legacy-web.als` from ordered explicit states to native Alloy 6 temporal modeling. Write `outputs/solution.als` and `outputs/report.md`. Do not use the network.

Preserve the domain intent and the names `User`, `Eve`, `WebApp`, `login`, and `buy`, but remove `util/ordering[State]` and the `State` signature. Use mutable relations, `init`, fully framed actions, `stutter`, `next`, and `traces`.

The source intentionally conflates all attacker-attributed behavior in one assertion. Replace it with separate claims:

- `AttackerCannotLogin`
- `AttackerCannotBuy`

Do not silently assume the attacker lacks a password or capability. Preserve a satisfiable attack witness so the model exposes missing security assumptions rather than making the assertions pass by inconsistency. Include at least one nontrivial ordinary witness and explicit scopes, step horizons, and `expect` values for every command.

Execute all commands with the bundled `alloy.jar`. The report must explain the semantic difference between a finite ordered `State` sequence and an Alloy 6 infinite lasso trace, list observed command results, and state the bounded evidence boundary.
