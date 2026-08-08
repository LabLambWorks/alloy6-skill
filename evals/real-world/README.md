# Real-world Alloy skill evaluation

This suite uses exact public repository revisions, historical issues, accepted
fixes, and an actual Analyzer counterexample artifact. It does not use invented
toy domains or synthetic mutations.

The runner fetches source revisions into a temporary directory, verifies each
declared license when the repository provides one, copies only the starting
artifacts into isolated agent workspaces, and removes the source checkout before
execution. Accepted upstream fixes remain hidden and are used only by the
deterministic grader. Exact output comparison is used only when the historical
patch itself is the task contract; behaviorally equivalent repairs are graded
by scoped diff and semantic structure instead of preferred syntax.

The four discovery cases cover:

1. NVIDIA memory-model litmus generation: real Alloy 6 migration PR.
2. Bitcoin Miniscript: real semantic abstraction defect and maintainer fix.
3. RISC-V RVWMO: real preserved-program-order rule correction against the
   normative ISA text.
4. IoTCOM: real T7 counterexample XML from the ISSTA 2020 artifact.

Two held-out cases cover a Scroll zk-rollup FIFO/accounting correction and the
AlloyTools hotel-model Alloy 6 quote regression.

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

Agents run without network access or user configuration. The runner stores
transcripts, timing, deterministic assertion grades, source receipts, and an
aggregate `benchmark.json`. One run per case is exploratory evidence; repeat
discriminating cases before making comparative claims.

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
`grading.json`, `timing.json`, and the aggregate benchmark. It never asks the
agent to regenerate an answer.
