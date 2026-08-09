# Real-world Alloy skill evaluation

This suite uses exact public repository revisions, historical issues, accepted
fixes, and an actual Analyzer counterexample artifact. It does not use invented
toy domains or synthetic mutations.

The runner fetches source revisions into a temporary directory, verifies each
declared license when the repository provides one, copies only the starting
artifacts into isolated agent workspaces, and removes the source checkout before
execution. Accepted upstream fixes are excluded from both the task workspace and
installed skill and are used only by the deterministic grader. Exact output
comparison is used only when the historical patch itself is the task contract;
behaviorally equivalent repairs are graded by scoped diff and semantic structure
instead of preferred syntax.

The four discovery cases cover:

1. NVIDIA memory-model litmus generation: real Alloy 6 migration PR.
2. Bitcoin Miniscript: real semantic abstraction defect and maintainer fix.
3. RISC-V RVWMO: real preserved-program-order rule correction against the
   normative ISA text.
4. IoTCOM: real T7 counterexample XML from the ISSTA 2020 artifact.

Two held-out cases cover a Scroll zk-rollup FIFO/accounting correction and the
AlloyTools hotel-model Alloy 6 quote regression.

The corrected discovery rubric has 26 criteria. Three source checks that all
measured the same RISC-V helper choice are one grouped criterion; totals from
the historical 28-check rubric are not denominator-comparable. See the
[integrity-audit report](../results/2026-08-09-audit-remediation.md).

Run one fresh process per case and configuration:

```sh
python3 evals/real-world/run_benchmark.py \
  --workspace /tmp/alloy6-real-world/iteration-1 \
  --alloy-jar /path/to/org.alloytools.alloy.dist.jar \
  --alloy6-skill skills/alloy6 \
  --external-root /path/to/ohpauleez-devbox \
  --config alloy6 \
  --config alloy-more
```

Each job receives a fresh `CODEX_HOME`, with user configuration and rules
disabled. Agents are instructed not to use the network, but the runner does not
enforce network isolation at the operating-system boundary. The runner stores
transcripts, timing, deterministic assertion grades, source receipts, and an
aggregate `benchmark.json`. A nonzero executor exit invalidates the run and
forces its rubric score to zero. Criterion totals are rubric checks, not
independent capability measurements; correlated checks for one semantic repair
are grouped into one criterion. One run per case is exploratory evidence;
repeat discriminating cases before making comparative claims.

Reapply a corrected deterministic rubric without rerunning unchanged agent
outputs:

```sh
python3 evals/real-world/run_benchmark.py \
  --workspace /tmp/alloy6-real-world/iteration-1 \
  --regrade-workspace /tmp/alloy6-real-world/iteration-1 \
  --alloy-jar /path/to/org.alloytools.alloy.dist.jar \
  --alloy6-skill skills/alloy6 \
  --external-root /path/to/ohpauleez-devbox \
  --config alloy6 \
  --config alloy-more
```

Regrading fetches the same provenance-locked oracles and changes only
`grading.json`, `regrade-receipt.json`, and the aggregate benchmark. Persisted
execution timing and exit status remain unchanged. It never asks the agent to
regenerate an answer and refuses legacy runs that did not record the required
executor, output, transcript, and tool receipts.
