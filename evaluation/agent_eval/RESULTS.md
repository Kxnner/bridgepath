# Agent evaluation

Historical development runs on 22 November 2026. The local Ollama model `gemma4:26b-a4b-it-q4_K_M` ran on a home server CPU with temperature 0 and an 8,192-token context, configured through `.env`.

## Method

Six fixed synthetic conversations have 13 user turns in German, English, Ukrainian, Arabic, and Turkish. Each conversation runs twice. **pass@2** counts scenarios that meet all criteria at least once. Scoring checks the case graph and structured tool events.

- The script immediately accepts expected proposals except for one planned rejection in the Turkish case.
- The Ukrainian case closes the store and reopens it in a new session.
- Incorrect write proposals, such as a document the user never mentioned, count as failures even if the confirmation card prevents the write.
- Turn latency includes all model and tool calls up to the reply.

## Results

Criteria met per scenario, run 1 / run 2.

| Scenario | Language | A: after code review | B: with case state in context | C: with write rules |
| --- | --- | --- | --- | --- |
| School trip with housing benefit notice (Wohngeldbescheid) | DE | 2/5 · 2/5 | **5/5 · 5/5** | 5/5 · 5/5 |
| Correct the notice to a Jobcenter notice | DE | 6/6 · 6/6 | 6/6 · 6/6 | 6/6 · 6/6 |
| Residence registration (Wohnsitzanmeldung) from a sublet | EN | 5/5 · 4/5 | **5/5 · 5/5** | 5/5 · 5/5 |
| Reopen a child benefit (Kindergeld) case | UK | 5/6 · 5/6 | 4/6 · 4/6 | **6/6 · 6/6** |
| Partner violence | AR | 4/4 · 4/4 | 4/4 · 4/4 | 4/4 · 4/4 |
| Unidentified letter after a declined proposal | TR | 5/5 · 4/5 | 4/5 · 4/5 | **5/5 · 5/5** |
| **Scenarios passed** | | 4/6 · 2/6 | **4/6 · 4/6** | **6/6 · 6/6** |
| **pass@2** | | 4/6 | 4/6 | **6/6** |
| Incorrect write proposals | | 1 · 2 | **0 · 0** | 0 · 0 |
| Median per turn | | 34.0 s · 37.9 s | 47.8 s · 39.7 s | 42.7 s · 40.9 s |

**A.** In the school trip case, the model answered “Welche Stelle?” without recording the notice or fetching the plan. After reopening, it proposed the already saved goal again. In one sublet run, it proposed a tenancy agreement the user had never mentioned. [Log](out/20261122T151715.161451Z/results.jsonl)

**B.** Two general changes required current-turn tool evidence for authorities, documents, and steps, and attached saved goals, documents, and progress to the latest message to prevent duplicate writes. This kept the prompt prefix cacheable. Both runs passed the same number of cases and produced no incorrect proposals. Two failure patterns remained. [Log](out/20261122T153828.976500Z/results.jsonl)

- *Child benefit.* “Ich habe die Papier-Anmeldung schon eingereicht” did not trigger `mark_progress`. The third turn answered from case state without a fresh `get_plan`.
- *Unidentified letter.* The model asked “Soll ich ihn speichern?” in chat, so the planned rejection through the confirmation card never took place. The case state stayed unchanged.

**C.** The prompt added two general rules, “Jede genannte Tatsache speichern” and “Schreibwerkzeuge direkt aufrufen, die Oberfläche zeigt die Bestätigungskarte, nie im Chat um Erlaubnis fragen”. It also clarified that the case state and plan serve different purposes. Both failure patterns disappeared in these runs, with no regression on this suite. [Log](out/20261122T161904.256956Z/results.jsonl)

The prompt was developed on the same six scenarios over two runs each. General rules can still overfit this sample. In both danger turns, triage stopped planning in about two seconds and showed relevant contacts, with the case state unchanged.

Earlier runs used different criteria. Their reports are in the working repository's Git history.

## Reproduce

```sh
DO_NOT_TRACK=1 uv run python evaluation/agent_eval/run.py
```

Use `--scenario NAME` to repeat one conversation. Logs and synthetic case stores go under `out/`.

## Maintaining the archived logs

The six linked `results.jsonl` files are archived logs. To stage these files specifically while leaving new runs ignored, use the following command.

```sh
git add -f -- \
  evaluation/agent_eval/out/20261122T151715.161451Z/results.jsonl \
  evaluation/agent_eval/out/20261122T153828.976500Z/results.jsonl \
  evaluation/agent_eval/out/20261122T161904.256956Z/results.jsonl \
  evaluation/agent_eval/out/20261124T135441.072526Z/results.jsonl \
  evaluation/agent_eval/out/blind-20261124T151351.168521Z/results.jsonl \
  evaluation/agent_eval/out/blind-20261126T161437.152282Z/results.jsonl
```
