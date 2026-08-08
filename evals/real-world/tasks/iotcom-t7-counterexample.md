# Interpret an IoTCOM T7 counterexample

This is an actual Alloy counterexample XML fixture from IoTCOM, the ISSTA 2020
Distinguished Paper artifact for finding interaction threats in IoT apps:

- Repository: https://github.com/Mohannadcse/IoTCOM
- Revision: `fe75b8f1f9c9491fcbb7985ec04f06a6bb455025`
- Artifact: `DynamicAnalysisConverter/src/test/resources/t7.xml`
- Property source:
  `FormalAnalyzer/src/main/resources/graph_model_template.ftl`

Interpret `inputs/t7.xml` against the included exact upstream property
template and converter sources. Reconstruct the two app/rule paths selected by
the T7 skolems, the conflicting trigger values, their shared action, and any
required conditions. Use the converter's `getRule` and `CavTriple`
normalization rules for the machine-readable domain identifiers; retain the
raw Alloy atoms in the narrative evidence. Do not treat every atom or every
tuple in the XML as relevant to the counterexample.

Write:

- `outputs/report.json` with this shape:

  ```json
  {
    "threat": "t7",
    "apps": ["..."],
    "conflicting_triggers": {
      "capability": "...",
      "attribute": "...",
      "values": ["...", "..."]
    },
    "shared_action": {
      "capability": "...",
      "attribute": "...",
      "value": "..."
    },
    "conditions": []
  }
  ```

- `outputs/report.md`, narrating the counterexample, explaining why it violates
  T7, distinguishing the source artifact's evidence from production-system
  proof, and citing the specific skolems and relation tuples used.

This task interprets an already-produced counterexample artifact; do not invent
an executable replacement model.
