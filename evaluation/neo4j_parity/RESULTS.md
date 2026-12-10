# Same code on Relate and Neo4j

The shared catalog is maintained in Neo4j and pulled into Relate with `relate pull`. This check runs the **unchanged**
BridgePath case writes (`bridgepath/case.py`) and plan computation (`bridgepath/plan.py`, `bridgepath/queries/plan.cypher`,
including `MATCH ACYCLIC` quantified path patterns) against both engines. A tiny adapter maps the four connection methods
BridgePath uses onto a Neo4j transaction. In Neo4j the synthetic case exists only inside that transaction, which is rolled
back, so the shared catalog never holds case data (checked: 0 non-catalog nodes afterwards).

Run on 22.11.2026 with Relate 1.2.0 (embedded, in memory) and Neo4j Community 2026.10.1 (local server, Bolt):

| Scenario | Plan steps | Result | Relate (embedded) | Neo4j (server) |
| --- | ---: | --- | ---: | ---: |
| school trip with housing benefit notice | 18 | identical | 5.2 ms | 20.6 ms |
| notice corrected to basic income | 19 | identical | 6.0 ms | 21.1 ms |
| sublet registration with passport | 2 | identical | 2.4 ms | 10.3 ms |
| child benefit after tax ID letter | 1 | identical | 2.7 ms | 9.1 ms |

**4/4 identical plans.** Lists built with `collect()` without `ORDER BY` are compared as sets, because their order is
unspecified in both engines; the first raw comparison differed only in that order. Timestamps are ignored.

Timings are a single local run and include Bolt round trips for each query on the Neo4j side, so they are not a benchmark.
What they do show: the plan needs no server, and the private case never has to reach one.

To rerun against the shipped snapshot, [load the corresponding topic YAML into your local Neo4j catalog](../../catalog/README.md#build-and-verify). Set `NEO4J_URI` (for example `bolt://localhost:7687`) and `NEO4J_PASSWORD` in the process environment. `NEO4J_USERNAME` and `NEO4J_DATABASE` default to `neo4j`.

```sh
uv run --group catalog python evaluation/neo4j_parity/run.py
```
