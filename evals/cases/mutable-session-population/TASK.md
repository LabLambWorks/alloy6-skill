# Mutable session population

Create `outputs/solution.als` and `outputs/report.md`. Do not use the network.

Model users and a top-level `var sig Session` whose atoms can appear and disappear over time. Every session has one owner. A singleton registry tracks which current sessions are authenticated.

Define:

- `login[u]`, which creates exactly one atom from `Session' - Session`, assigns it to `u`, and authenticates it;
- `logout[s]`, which removes exactly one current session and its authentication;
- `stutter`, which preserves both the mutable population and authentication relation;
- reusable `init`, exclusive `next`, and `traces` predicates;
- event kinds plus parameter-binding relations for login and logout.

Do not try to choose a newly created session with `some s: Session`, because that quantifies over the current population. Do not use `let` as a frozen cross-state snapshot.

Include an exact login-logout-then-idle scenario, an assertion that every authenticated session currently exists, and an assertion that exactly one concrete event occurs per transition. Give every command explicit structural scopes, step horizons, and `expect` values. Execute all commands with the bundled `alloy.jar` and report current/next population semantics plus the bounded evidence boundary.
