# Literate document-lifecycle model

Create `outputs/solution.md` as a literate Alloy 6 model and `outputs/report.md` as its evidence report. Do not use the network.

Model users and files in a singleton store. The store has mutable uploaded files, trashed files, and a `File -> User` sharing relation. Define `upload`, `share`, `delete`, and `stutter` actions with complete frame conditions. Deleting a file must remove every share for that file. Sharing is allowed only for an uploaded, non-trashed file.

Keep `init`, `next`, and `traces` as reusable predicates; do not put requirements or trace behavior in a `fact`. Idle behavior is valid. Expose a derived `EventKind` view and separate parameter-binding relations so two simultaneous bindings of one action kind are detectable.

Include:

1. A satisfiable exact scenario that uploads, shares, deletes, then stutters forever.
2. An assertion that no trashed file is shared.
3. An assertion that exactly one concrete event occurs per transition.
4. Explicit scopes, step horizons, and `expect` values on every command.

The Markdown must begin with `---` frontmatter and use an exact lowercase `alloy` fence. Execute every command with the bundled `alloy.jar`. In the report, record the commands and observed outcomes, then state the structural scope, temporal horizon, and what remains outside the model. Use “no counterexample found within …”, never “proved safe.”
