"""Validate the repository ontology against the bundled 1.1.0 specification."""

import json
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent


def main() -> None:
    spec = json.loads((HERE / "ontology-spec-1.1.0.schema.json").read_text())
    ontology = yaml.safe_load((HERE / "ontology.yaml").read_text())
    Draft202012Validator.check_schema(spec)
    Draft202012Validator(spec).validate(ontology)
    print("ontology.yaml conforms to the Ontology Graph Specification 1.1.0.")


if __name__ == "__main__":
    main()
