#!/usr/bin/env python3
"""Extract a deterministic, raw-identifier slice from an Alloy XML instance."""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def atom_labels(tuple_element: ET.Element) -> list[str]:
    return [atom.attrib["label"] for atom in tuple_element.findall("atom")]


def selected_skolems(instance: ET.Element, prefixes: list[str]) -> list[dict[str, Any]]:
    selected = []
    for skolem in instance.findall("skolem"):
        label = skolem.attrib.get("label", "")
        if prefixes and not any(label.startswith(prefix) for prefix in prefixes):
            continue
        tuples = sorted(atom_labels(item) for item in skolem.findall("tuple"))
        selected.append({"label": label, "tuples": tuples})
    return sorted(selected, key=lambda item: item["label"])


def relevant_fields(
    instance: ET.Element,
    seeds: set[str],
    field_names: set[str],
    expand_depth: int,
) -> tuple[list[dict[str, Any]], set[str]]:
    fields = []
    for field in instance.findall("field"):
        label = field.attrib.get("label", "")
        if field_names and label not in field_names:
            continue
        fields.append(
            {
                "label": label,
                "id": field.attrib.get("ID"),
                "parent_id": field.attrib.get("parentID"),
                "tuples": sorted(atom_labels(item) for item in field.findall("tuple")),
            }
        )

    connected = set(seeds)
    frontier = set(seeds)
    selected_tuples: dict[int, set[tuple[str, ...]]] = {}
    for _ in range(expand_depth + 1):
        additions: set[str] = set()
        for index, field in enumerate(fields):
            for item in field["tuples"]:
                if frontier.intersection(item):
                    selected_tuples.setdefault(index, set()).add(tuple(item))
                    additions.update(item)
        frontier = additions - connected
        connected.update(additions)
        if not frontier:
            break

    sliced = []
    for index, field in enumerate(fields):
        tuples = [list(item) for item in sorted(selected_tuples.get(index, set()))]
        if tuples:
            sliced.append({**field, "tuples": tuples})
    sliced.sort(key=lambda item: (item["label"], item["parent_id"] or "", item["id"] or ""))
    return sliced, connected


def signature_memberships(instance: ET.Element, atoms: set[str]) -> list[dict[str, Any]]:
    memberships = []
    for signature in instance.findall("sig"):
        members = sorted(
            atom.attrib["label"]
            for atom in signature.findall("atom")
            if atom.attrib.get("label") in atoms
        )
        if members:
            memberships.append(
                {
                    "label": signature.attrib.get("label", ""),
                    "id": signature.attrib.get("ID"),
                    "atoms": members,
                }
            )
    return sorted(memberships, key=lambda item: (item["label"], item["id"] or ""))


def slice_document(
    xml_path: Path,
    prefixes: list[str],
    field_names: set[str],
    expand_depth: int,
) -> dict[str, Any]:
    root = ET.parse(xml_path).getroot()
    instances = []
    for index, instance in enumerate(root.findall("instance")):
        skolems = selected_skolems(instance, prefixes)
        seeds = {
            atom
            for skolem in skolems
            for item in skolem["tuples"]
            for atom in item
        }
        fields, connected = relevant_fields(instance, seeds, field_names, expand_depth)
        instances.append(
            {
                "index": index,
                "command": instance.attrib.get("command"),
                "filename": instance.attrib.get("filename"),
                "skolems": skolems,
                "signatures": signature_memberships(instance, connected),
                "fields": fields,
            }
        )
    return {
        "source": str(xml_path),
        "identifier_layer": "raw Alloy XML labels; no application normalization applied",
        "skolem_prefixes": prefixes,
        "field_filter": sorted(field_names),
        "expand_depth": expand_depth,
        "instances": instances,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", type=Path)
    parser.add_argument("--skolem-prefix", action="append", default=[])
    parser.add_argument("--field", action="append", default=[])
    parser.add_argument("--expand-depth", type=int, default=0)
    args = parser.parse_args()
    if args.expand_depth < 0:
        parser.error("--expand-depth must be non-negative")
    result = slice_document(
        args.xml,
        args.skolem_prefix,
        set(args.field),
        args.expand_depth,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
