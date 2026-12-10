# Historical UI functional test, 26 November 2026

Playwright ran against the live app with `openai:gpt-6-luna` after the recommended route and preview changes. **27/27 checks passed**, with zero JavaScript errors.

- **Language and help.** Switched between German and Arabic, checked right-to-left layout, and opened immediate-help contacts.
- **Case creation.** Started a saved case and checked the displayed case ID and case actions.
- **Confirmations.** Checked that the card and preview appeared, that declining was acknowledged, and that the preview cleared or another card was pending. The script clicked through subsequent confirmations and counted accepted cards.
- **Plan and graph.** Checked populated steps and result text, Plan and Graph tab navigation, and the node list and details.
- **Cypher panel.** Checked that the panel showed Cypher, clicked Copy, and checked that Escape closed the panel. The clipboard assertion was for the case ID.
- **Case management.** Checked that Close returned to the start screen, reopening restored the step count (6), and deleting returned to the start screen.
- **Crisis and mobile.** Checked that the crisis reply displayed emergency contacts and that the 360 px viewport had no horizontal scrolling.

A separate model-free walkthrough reported **8/8** with no errors. It used real preview graphs from `agent._preview` and supplied chat responses as SSE events. It exercised declining, confirming, switching routes, and correcting the notice to basic income support (Bürgergeld), which made the Jobcenter route the recommendation. It also covered dark mode, right-to-left layout, the 360 px viewport, and reduced motion. Its script is unavailable in the repository.

In `bridgepath/static/screenshots/`, `02-confirmation.png` shows the card and preview in Steps, `02b-confirmation-plan.png` shows the same preview in Plan, and `08-steps.png` shows the recommended route and its reason.

Configure a model and set `BRIDGEPATH_WEB_PORT=8765` in `.env`. The recorded cloud run cost about 0.2–0.5 US cents. Install Chromium once, then start the server and test in separate terminals using the commands below.

```sh
uv run --with playwright playwright install chromium
uv run python -m bridgepath.web
uv run --with playwright python evaluation/ui/func_check.py data/ui-check
```

## Runs on 30 Nov 2026 (submission state)

| Chat model | Result | Note |
| --- | ---: | --- |
| `openai:gpt-6-luna` (cloud) | 27/27 | After the fixes for internal case-state echoes and the reply language. |
| `ollama:gemma4:26b-a4b-it-q4_K_M` (local, CPU) | 23/24 | In this run the model answered the first message without proposing a change, so the decline branch was skipped. |
| `ollama:qwen3.5:4b-q4_K_M` (local, CPU) | 24/27 | Classified "please save my goal" as a medical emergency and claimed a save after a decline; too small for this agent. |

Viewer mode without any model (README "Try it in 2 minutes"): case opened, steps, plan, graph and query shown, chat disabled, no console errors.
