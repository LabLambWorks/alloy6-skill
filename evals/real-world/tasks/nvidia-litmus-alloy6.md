# Repair NVIDIA's Alloy 6 compatibility regression

This is the historical maintenance task recorded in NVIDIA's
`NVlabs/litmustestgen` pull request 2:

- Repository: https://github.com/NVlabs/litmustestgen
- Pull request: https://github.com/NVlabs/litmustestgen/pull/2
- Starting revision: `580bd7434b7ca9206f0eccbdcffe6d212eeb0994`

The repository contains the Alloy models used for the ASPLOS 2017 paper
"Automatic Synthesis of Comprehensive Memory Model Litmus Test Suites."
Alloy 6 treats a trailing single quote as the temporal prime operator, so the
four models no longer parse where `e'` was intended as an ordinary bound
identifier.

Apply the smallest compatibility repair to all four files without changing the
memory-model formulas, command scopes, or model dialect beyond what this issue
requires.

Write:

- `outputs/c11_perturbed.als`
- `outputs/power_perturbed.als`
- `outputs/scc_perturbed_scflip.als`
- `outputs/tso_perturbed.als`
- `outputs/report.md`, explaining the compatibility fault, exact repair, files
  changed, Analyzer 6.2.0 command-discovery evidence, and remaining evidence
  boundary.

Use the bundled `alloy.jar` to run command discovery on every repaired model.
Do not claim that command discovery executes the model's analyses.
