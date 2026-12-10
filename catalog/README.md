# Berlin catalog

`topics/*.yaml` contains the curated data. `katalog.rl` is the public Relate store built from those files. The verification notes document the evidence and the limits of the catalog. [Catalog verification](VERIFICATION.md)

To add a topic, create a YAML file in `topics/` and include the sections you need. Shared entries and catalog metadata live in `topics/core.yaml`. Relationships can reference IDs from other files. The loader sets `topic` on goals and services to the filename stem, except for entries from `core.yaml`.

Build and pull check the merged files for duplicate IDs, missing endpoints, invalid relationship types, and missing required properties. Requirements need a source and a quotation. Goals need a corresponding service. Services need a source and a responsible authority.

## Build and verify

You need the project environment with Relate 1.2.0, the local Relate CLI, and a **dedicated local Neo4j database** named `neo4j` (Community, Bolt 7687, HTTP 7474). Set `NEO4J_PASSWORD` in the process environment. The build replaces all data in that database.

Run from the repository root.

```sh
uv run --group catalog python schema/validate_ontology.py
uv run --group catalog python catalog/build_neo4j.py
uv run --group catalog python catalog/pull_catalog.py
uv run python cq/run_cq.py
```

The pull disables telemetry, reads the password from the process environment, and verifies the export before replacing `katalog.rl`. Temporary files are written to `catalog/out/`. [Competency question results](../cq/CQ_RESULTS.md)

You can verify the shipped snapshot against the YAML without Neo4j. The quotation checker fetches the official URLs and reports unreadable pages and wording differences.

```sh
uv run --group catalog python -c 'from catalog.pull_catalog import HERE, verify; verify(HERE / "katalog.rl")'
uv run --group catalog python catalog/check_quotes.py
```
