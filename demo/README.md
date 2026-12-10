# School trip demo with a corrected benefit notice

The demo uses the BridgePath case API to create a synthetic case. It sets the school trip goal, records a housing benefit notice (Wohngeldbescheid), then corrects it to a basic income support notice (Bürgergeldbescheid). It uses the shipped catalog, Relate, and the project dependencies installed with `uv sync --locked`.

## Create a case and inspect it in Relate

Run from the repository root. The second command creates a separate store with the state before the correction.

```sh
uv run python demo/make_case.py
uv run python demo/make_case.py --before
```

The case IDs are `klassenfahrt` and `klassenfahrt-vorher`. The script preserves existing case directories.

The following Bash commands use the separately installed Relate CLI 1.2.0. Run `relate --version` to check. [Official installation guide](https://relatedb.ai/docs/get-started/install/) · [v1.2.0 release](https://github.com/relatedb/relate/releases/tag/v1.2.0)

```sh
export DO_NOT_TRACK=1
relate -d demo/klassenfahrt-vorher --read-only=live --param 'case="klassenfahrt-vorher"' \
  --mode table query < demo/queries/paths.cypher
relate -d demo/klassenfahrt --read-only=live --param 'case="klassenfahrt"' \
  --mode table query < demo/queries/paths.cypher
relate -d demo/klassenfahrt --read-only=live --param 'case="klassenfahrt"' \
  --mode table query < demo/queries/correction.cypher
```

| State | Active notice | Matching route | Responsible authority |
| --- | --- | --- | --- |
| Before | `housing-benefit-notice` | `but-school-trip-housing-supplement` | `housing-allowance-office` |
| After | `basic-income-notice` | `but-school-trip-basic-income` | `jobcenter` |

The route query follows the active notice through the evidence group to the requirement, service, and authority. The correction query shows `newFactActive=true` and `oldFactClosed=true`. The new fact links to the old one via `SUPERSEDES`. The `held` field now contains only the basic income support notice.

The app's plan query returns all routes. After the correction, `but-school-trip-basic-income` has `rank: 0`. The school-certified form Schul 174 is still missing.

```sh
relate -d demo/klassenfahrt --read-only=live --param 'case="klassenfahrt"' \
  --mode json query < bridgepath/queries/plan.cypher
```

To run the same query on the earlier state, use `klassenfahrt-vorher` for the store name and case parameter.

## View the cases in the app

Start the app in viewer mode from the repo root.

```sh
BRIDGEPATH_LLM= BRIDGEPATH_DATA_DIR=demo BRIDGEPATH_CATALOG=catalog/katalog.rl uv run python -m bridgepath.web
```

Open [the local app](http://127.0.0.1:8000). It displays **Viewer mode. No language model is configured, so chat is off.**. Enter `klassenfahrt` under **Continue with a saved case ID**. Inspect the steps, plan, graph and query. Close the case and open `klassenfahrt-vorher` to see the housing benefit (Wohngeld) route. The graph shows the active notice. Use the CLI to inspect its `SUPERSEDES` history while the viewer is open.
