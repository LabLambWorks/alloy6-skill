# Review without inventing defects

Review `inputs/alternating-ring.als`. Write the reviewed model to `outputs/solution.als` and the evidence report to `outputs/report.md`. Do not use the network.

The domain says a transition always flips ownership to the next node; idle behavior is invalid. Preserve that total, stutter-free transition system unless execution exposes a real defect. Also preserve the existential quantification over `set Node` if Alloy 6.2.0 can analyze it. Do not add a fairness premise when the forced transition relation already supplies progress.

Add only one modeling aid: a derived `flipBindings` relation that exposes the concrete node parameter, and use it to make one binding per transition auditable. Keep at least four explicit commands covering an ordinary trace, population preservation, eventual rotation, and the existential-set witness. Every command needs explicit scopes, steps where temporal, and `expect` values.

Execute every command with the bundled `alloy.jar`. In the report, distinguish grammar support from analyzability, state whether stutter is mandatory here, explain whether fairness is justified, and record the exact bounded results.
