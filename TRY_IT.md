# Try it: two cases to click through

Both cases need chat. Set up a model first ([local Ollama or cloud](AGENTS.md)). The answers are written by a language model, so the wording varies between runs. The plan on the right comes from the graph and is the same every time. With a slow local model an answer can take a minute.

## Case 1 · A cheaper bus ticket (simple)

Shows how a short chat fills the family's case graph and how the plan shrinks once a document is known.

1. Start the app with `uv run python -m bridgepath.web` and open `http://127.0.0.1:8000`.
2. Click **Start a case**.
3. Type: `I get Bürgergeld. Can I get a cheaper ticket for bus and train in Berlin?`
4. A card **Add to your plan?** proposes the goal **Pay less for public transport**. The plan shows a dashed preview with **Berlin Ticket S**. Click **Add**.
5. Type: `Yes, I live in Berlin and I have my Bürgergeld award notice.`
6. The next card proposes to record the **Basic income support award notice (SGB II)**. Click **Add**. Confirm any follow-up card the same way.

**What you should see:** In **Steps**, the award notice is marked **Available** and the question about living in Berlin is answered. A valid identity document is what remains. Click **Graph** to see the case node linked to the goal, the notice and the ticket route.

**What it shows:** The model only proposes facts. Each fact is saved after you click **Add**. Relate then computes the plan from the catalog graph and the case graph.

## Case 2 · Wrong document, wrong office (the core demo)

Shows the preview of a correction before anything is saved.

1. Create the starting case and start the app with it.

   ```sh
   uv run python demo/make_case.py --before
   BRIDGEPATH_DATA_DIR=demo BRIDGEPATH_CATALOG=catalog/katalog.rl uv run python -m bridgepath.web
   ```

2. Enter `klassenfahrt-vorher` under **Continue with a saved case ID** and click **Open**. **Steps** shows a school trip goal, a **Housing benefit award notice** and the **District housing allowance office** at the last step.
3. Type: `Please replace my Wohngeld award notice with my Bürgergeld award notice from the Jobcenter. I entered the same letter under the wrong type.`
4. A card proposes to replace the document. The plan shows **Preview, not saved yet** and now points to the **Jobcentre for the district of residence**. Nothing is saved yet.
5. Click **Replace**.

**What you should see:** The recommended route switches to the Jobcentre and the list gets shorter. **School confirmation of the multi-day school trip (Schul 174)** stays **Missing**. Click **Show query** to see the Cypher that computes the plan.

**What it shows:** Relate applies the proposed change in a transaction, recomputes the plan and rolls it back, so the person sees the effect first. After **Replace**, the old notice is kept and linked to the new one with `SUPERSEDES`.

To repeat case 2, delete `demo/klassenfahrt-vorher` and run the first command again. Without a model, the same two states are viewable in [viewer mode](README.md#try-it-in-2-minutes-without-a-model).
