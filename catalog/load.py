"""Load and validate the curated topic files."""

import hashlib
import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
TOPICS = HERE / "topics"
ONTOLOGY = HERE.parent / "schema" / "ontology.yaml"
SUMMARY_LIMIT = 600
LABELS = {
    "sources": "Source",
    "goals": "Goal",
    "services": "Service",
    "requirements": "Requirement",
    "evidence_lists": "EvidenceTypeList",
    "document_types": "DocumentType",
    "conditions": "Condition",
    "authorities": "Authority",
    "contacts": "Contact",
}
REQUIRED_LINKS = {
    "Requirement": (("from", "SUPPORTED_BY"),),
    "Goal": (("to", "ACHIEVES"),),
    "Service": (("from", "DESCRIBED_BY"), ("from", "HANDLED_BY")),
}
TYPES = {
    "STRING": lambda v: isinstance(v, str),
    "DATE": lambda v: isinstance(v, date) and not isinstance(v, datetime),
    "BOOLEAN": lambda v: isinstance(v, bool),
    "INTEGER": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "FLOAT": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "LIST<STRING>": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
}


def load_catalog() -> dict[str, Any]:
    """Combine all topics before resolving references between them."""
    ontology = yaml.safe_load(ONTOLOGY.read_text(encoding="utf-8"))
    catalog: dict[str, Any] = {key: [] for key in (*LABELS, "relationships")}
    nodes: dict[str, tuple[str, Path]] = {}
    edges: list[tuple[dict[str, Any], Path]] = []
    for path in sorted(TOPICS.glob("*.yaml")):
        with path.open(encoding="utf-8") as file:
            data = yaml.safe_load(file)
        if not isinstance(data, dict):
            raise ValueError(f"{path}: Catalog file must be a mapping.")
        if "meta" in data:
            if "catalog-meta" in nodes:
                _, previous = nodes["catalog-meta"]
                raise ValueError(f"{path}: Duplicate ID 'catalog-meta' (in {previous}).")
            nodes["catalog-meta"] = ("CatalogMeta", path)
            catalog["meta"] = data.pop("meta")
        for section, rows in data.items():
            if section not in LABELS and section != "relationships":
                raise ValueError(f"{path}: Unknown section {section!r}.")
            if not isinstance(rows, list):
                raise ValueError(f"{path}: Section {section!r} must be a list.")
            if section == "relationships":
                edges.extend((row, path) for row in rows)
                continue
            for row in rows:
                node_id = row.get("id") if isinstance(row, dict) else None
                if not isinstance(node_id, str) or not node_id:
                    raise ValueError(f"{path}: Invalid ID {node_id!r} in {section!r}.")
                if node_id in nodes:
                    previous_label, previous = nodes[node_id]
                    raise ValueError(
                        f"{path}: Duplicate ID {node_id!r} ({section}, "
                        f"already defined as {previous_label} in {previous})."
                    )
                nodes[node_id] = (LABELS[section], path)
                if section in {"goals", "services"}:
                    if path.stem == "core":
                        row.pop("topic", None)
                    else:
                        row["topic"] = path.stem
                if section == "sources" and isinstance(row.get("retrievedAt"), str):
                    try:
                        row["retrievedAt"] = date.fromisoformat(row["retrievedAt"])
                    except ValueError as exc:
                        raise ValueError(
                            f"{path}: Invalid retrievedAt for {node_id!r}."
                        ) from exc
                label = LABELS[section]
                check_properties(
                    row, ontology["nodes"][label]["properties"], f"{path}: {label} {node_id!r}"
                )
                if label == "Service":
                    for key in ("summary", "summaryEn"):
                        value = row.get(key) or ""
                        if not value.strip() or len(value) > SUMMARY_LIMIT:
                            raise ValueError(
                                f"{path}: Service {node_id!r}: {key} must contain text with "
                                f"at most {SUMMARY_LIMIT} characters."
                            )
                catalog[section].append(row)
    meta = catalog.get("meta")
    if not isinstance(meta, dict):
        raise ValueError(f"{TOPICS}: Missing 'meta' section for 'catalog-meta'.")
    for key in ("version", "region"):
        if not isinstance(meta.get(key), str) or not meta[key]:
            raise ValueError(f"{nodes['catalog-meta'][1]}: Missing meta.{key}.")
    catalog["relationships"] = validate_relationships(edges, nodes, ontology)
    meta["contentHash"] = content_hash(catalog)
    return catalog


def check_properties(
    values: dict[str, Any], spec: dict[str, dict[str, Any]], context: str
) -> None:
    """Enforce the ontology contract: required, type, one_of and no unknown keys."""
    if unknown := sorted(values.keys() - spec.keys()):
        raise ValueError(f"{context}: Unknown properties {unknown}.")
    for name, prop in spec.items():
        value = values.get(name)
        if value is None or value == "":
            if prop.get("must_exist"):
                raise ValueError(f"{context}: Missing required property {name!r}.")
            continue
        kind = prop.get("type")
        if kind not in TYPES or not TYPES[kind](value):
            raise ValueError(f"{context}: Property {name!r} must be of type {kind}.")
        if "one_of" in prop and value not in prop["one_of"]:
            raise ValueError(
                f"{context}: Property {name!r}={value!r} is not in {prop['one_of']}."
            )


def content_hash(catalog: dict[str, Any]) -> str:
    """Hash all nodes and edges canonically; source of truth for the catalog version."""
    meta = {k: v for k, v in catalog["meta"].items() if k != "contentHash"}
    content = {
        "meta": meta,
        **{key: sorted(catalog[key], key=lambda n: n["id"]) for key in LABELS},
        "relationships": sorted(
            catalog["relationships"], key=lambda r: (r["type"], r["from"], r["to"])
        ),
    }
    text = json.dumps(content, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate_relationships(
    edges: list[tuple[dict[str, Any], Path]],
    nodes: dict[str, tuple[str, Path]],
    ontology: dict[str, Any],
) -> list[dict[str, Any]]:
    definitions = defaultdict(dict)
    for spec in ontology["relationships"].values():
        definitions[spec["type"]][spec["from"]["node"], spec["to"]["node"]] = spec

    links: set[tuple[str, str, str]] = set()
    seen: set[tuple[str, str, str]] = set()
    relationships: list[dict[str, Any]] = []
    for row, path in edges:
        if not isinstance(row, dict):
            raise ValueError(f"{path}: Invalid relationship {row!r}.")
        source, target, kind = row.get("from"), row.get("to"), row.get("type")
        context = f"{path}: {source!r} -[{kind}]-> {target!r}"
        if not isinstance(kind, str) or kind not in definitions:
            raise ValueError(f"{context}: Unknown relationship type.")
        for endpoint in (source, target):
            if not isinstance(endpoint, str) or endpoint not in nodes:
                raise ValueError(f"{context}: Missing endpoint {endpoint!r}.")
        labels = (nodes[source][0], nodes[target][0])
        spec = definitions[kind].get(labels)
        if spec is None:
            raise ValueError(f"{context}: Invalid endpoint types {labels}.")
        properties = row.get("properties", {})
        if not isinstance(properties, dict):
            raise ValueError(f"{context}: 'properties' must be a mapping.")
        check_properties(properties, spec.get("properties", {}), context)
        source_id = properties.get("sourceId")
        if source_id is not None and nodes.get(source_id, ("",))[0] != "Source":
            raise ValueError(f"{context}: sourceId {source_id!r} does not refer to a Source.")
        condition_id = properties.get("whenYes")
        if condition_id is not None and nodes.get(condition_id, ("",))[0] != "Condition":
            raise ValueError(f"{context}: whenYes {condition_id!r} does not refer to a Condition.")
        if (kind, source, target) in seen:
            raise ValueError(f"{context}: Duplicate relationship (Neo4j and Relate merge these).")
        seen.add((kind, source, target))
        row["properties"] = properties
        links.update((("from", source, kind), ("to", target, kind)))
        relationships.append(row)

    for row in relationships:
        condition_id = row["properties"].get("whenYes")
        if condition_id is not None and ("ASKS", row["from"], condition_id) not in seen:
            raise ValueError(f"{row['from']!r}: Missing ASKS edge for whenYes {condition_id!r}.")
    for node_id, (label, path) in nodes.items():
        for direction, kind in REQUIRED_LINKS.get(label, ()):
            if (direction, node_id, kind) not in links:
                raise ValueError(f"{path}: {label} {node_id!r}: missing {kind} edge.")
    return relationships
