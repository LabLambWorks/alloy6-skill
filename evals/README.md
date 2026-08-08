# Alloy6 skill evaluation

This benchmark compares fresh agent processes under identical tasks, model, files, tools, and Analyzer version. The only configuration difference is the installed skill set:

- `no-skill`: no Alloy skill;
- `alloy6`: `skills/alloy6`;
- `external-suite`: both upstream `alloy` and `alloy-more` skills.
- `external-both`: both upstream skills, plus an evaluation-only instruction forcing the agent to read both completely. This isolates content coverage from automatic routing behavior.

Grades combine deterministic Alloy 6.2.0 command discovery/execution with case-specific structural checks. A successful `expect` gate is bounded model evidence, not proof of the production system or of larger scopes.

Run a new iteration into a non-existing workspace:

```sh
python3 evals/run_benchmark.py \
  --workspace /tmp/alloy6-eval/iteration-1 \
  --alloy-jar /path/to/org.alloytools.alloy.dist.jar \
  --alloy6-skill skills/alloy6 \
  --external-root /path/to/ohpauleez-devbox \
  --config alloy6 \
  --config no-skill
```

The runner uses the caller's existing Codex authentication through an isolated `CODEX_HOME`, disables user configuration and rules, and stores transcripts, timing, Analyzer receipts, and `grading.json` under each run directory. It fails instead of overwriting an existing iteration.
