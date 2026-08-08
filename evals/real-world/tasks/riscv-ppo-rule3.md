# Correct RISC-V RVWMO preserved-program-order rule 3

This task reproduces the rule-3 defect corrected in the real
`daniellustig/riscv-memory-model` history:

- Repository: https://github.com/daniellustig/riscv-memory-model
- Starting revision: `98a5052e7338d7b05f183a78fa01393eb2e78b5f`
- Upstream correction: `e99df873797664cc6c87d546810a6b1850b00723`
- Normative RVWMO section:
  https://docs.riscv.org/reference/isa/unpriv/rvwmo.html#_preserved_program_order

The relevant normative condition says that preserved program order includes an
earlier AMO or successful store-conditional and a later load when that load
returns the value written by the earlier operation.

Repair only the Alloy relation implementing overlapping-address ordering rule
3. Preserve every unrelated line, including the historical Alloy dialect and
the separate Linux-mapping experiments later in the file.

Write:

- `outputs/riscv.als`
- `outputs/report.md`, giving the relational and plain-language reading of the
  old and repaired expressions, identifying the normative clause, stating what
  was and was not executed, and describing the evidence boundary.

The bundled JAR is Alloy 6.2.0. Do not mass-migrate the historical model merely
to make this narrowly scoped semantic repair parse under a different dialect.
