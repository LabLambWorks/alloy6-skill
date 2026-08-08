#!/usr/bin/env python3
"""Regression tests for alloy_xml_slice.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alloy_xml_slice import slice_document


FIXTURE = """\
<alloy>
  <instance command="Check Safe" filename="model.als">
    <sig label="this/Node" ID="4">
      <atom label="this/Node$0"/><atom label="this/Node$1"/>
      <atom label="this/Node$2"/><atom label="this/Node$3"/>
    </sig>
    <field label="edge" ID="5" parentID="4">
      <tuple><atom label="this/Node$0"/><atom label="this/Node$1"/></tuple>
      <tuple><atom label="this/Node$1"/><atom label="this/Node$2"/></tuple>
      <tuple><atom label="this/Node$2"/><atom label="this/Node$3"/></tuple>
    </field>
    <skolem label="$Safe_n"><tuple><atom label="this/Node$0"/></tuple></skolem>
    <skolem label="$Other_n"><tuple><atom label="this/Node$3"/></tuple></skolem>
  </instance>
</alloy>
"""


class SliceDocumentTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "instance.xml"
        self.path.write_text(FIXTURE, encoding="utf-8")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_prefix_and_zero_depth_keep_only_the_first_edge(self) -> None:
        result = slice_document(self.path, ["$Safe_"], set(), 0)
        instance = result["instances"][0]
        self.assertEqual(["$Safe_n"], [item["label"] for item in instance["skolems"]])
        self.assertEqual(
            [["this/Node$0", "this/Node$1"]],
            instance["fields"][0]["tuples"],
        )

    def test_one_expansion_adds_one_more_edge_not_the_whole_graph(self) -> None:
        result = slice_document(self.path, ["$Safe_"], {"edge"}, 1)
        self.assertEqual(
            [
                ["this/Node$0", "this/Node$1"],
                ["this/Node$1", "this/Node$2"],
            ],
            result["instances"][0]["fields"][0]["tuples"],
        )


if __name__ == "__main__":
    unittest.main()
