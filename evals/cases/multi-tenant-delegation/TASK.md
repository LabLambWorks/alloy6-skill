# Multi-tenant delegation model

Create `outputs/solution.als` and `outputs/report.md`. Do not use the network.

Model `Tenant`, `User`, and `Resource`. Each resource belongs to exactly one tenant. Each tenant has:

- one primary auditor, injective across tenants;
- a `primaryContact` and `backupContact` that are disjoint for that tenant, while the same backup user may serve multiple tenants;
- a nonempty set of members;
- a nonempty set of approved members that is a subset of its members.

Users may delegate access to other users. Delegation must be acyclic. A user has effective access to a resource only when the user is an approved member of the resource’s tenant or is reachable by delegation from such an approved member. Do not accidentally grant access because two tenants share a contact.

Use declaration-level `disj` where it exactly expresses auditor injectivity and sibling-contact disjointness. Include:

1. A witness with exactly two tenants where one user is backup contact for both tenants but contacts remain locally disjoint.
2. A witness with a delegation chain of length at least two.
3. An assertion forbidding access to a tenant with no approved-member delegation path.
4. An assertion that delegation is acyclic.

Give every command explicit scopes and `expect` values. Execute all commands with the bundled `alloy.jar`. The report must separate domain assumptions, model definitions, claims, observed results, and bounded evidence.
