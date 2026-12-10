"""Functional regression walk-through of the BridgePath UI against a live server (real model)."""
import asyncio, sys
from playwright.async_api import async_playwright
URL = "http://127.0.0.1:8765/"
OUT = sys.argv[1]
results = []
def ok(name, cond, info=""): results.append((name, bool(cond), info)); print(("PASS " if cond else "FAIL ") + name, info)

async def wait_turn(pg, timeout=240):
    for _ in range(timeout):
        if await pg.locator(".confirmation button.primary:not([disabled])").count(): return "card"
        if await pg.is_enabled("#send-button") and await pg.locator("#message").is_editable(): return "done"
        await pg.wait_for_timeout(1000)
    return "timeout"

async def main() -> int:
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}, permissions=["clipboard-read", "clipboard-write"])
        pg = await ctx.new_page(); errors = []
        pg.on("pageerror", lambda e: errors.append(str(e))); pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
        await pg.goto(URL); await pg.wait_for_timeout(1500)
        await pg.wait_for_selector("#start button[data-text=start]:not([disabled])", timeout=60000)
        ok("Start button enabled", True)
        # language switch
        await pg.select_option("#language", "ar"); await pg.wait_for_timeout(400)
        ok("Arabic sets dir=rtl", await pg.evaluate("document.documentElement.dir") == "rtl")
        await pg.select_option("#language", "de"); await pg.wait_for_timeout(400)
        ok("German sets lang=de", await pg.evaluate("document.documentElement.lang") == "de")
        # emergency help
        await pg.click("#help"); await pg.wait_for_timeout(300)
        ok("Immediate help opens emergency contacts", await pg.locator("#emergency").is_visible() and "110" in (await pg.inner_text("#emergency")))
        await pg.click("#help"); await pg.wait_for_timeout(200)
        # start saved case
        ok("Save option available", await pg.locator("#save").count() == 1)
        await pg.click("#start button[data-text=start]"); await pg.wait_for_selector("#send:not([hidden])", timeout=120000)
        case_id = (await pg.inner_text("#case-id code")).strip()
        ok("Case started and case ID visible", len(case_id) >= 16, case_id)
        ok("Case actions visible", await pg.locator("#close").is_visible() and await pg.locator("#delete").is_visible())
        # turn 1: decline first proposal
        await pg.fill("#message", "Meine Tochter fährt auf Klassenfahrt. Wir haben einen Wohngeldbescheid.")
        await pg.click("#send-button")
        st = await wait_turn(pg)
        ok("Confirmation card appears", st == "card", st)
        await pg.screenshot(path=f"{OUT}/f1-card.png")
        if st == "card":
            note = await pg.inner_text("#preview-note")
            ok("Preview visible while the card is open", "Vorschau" in note
               and await pg.locator("#map.is-preview").count() == 1, note[:60])
            await pg.locator(".confirmation button:not(.primary):not([disabled])").last.click()
            await pg.wait_for_selector(".confirmation .decision:has-text('Nicht hinzugefügt')", timeout=60000)
            # A further card may follow with its own preview; otherwise the preview must be gone.
            gone = await pg.inner_text("#preview-note") == "" and await pg.locator("#map.is-preview").count() == 0
            ok("Preview clears after declining", gone or await pg.locator(
                ".confirmation button.primary:not([disabled])").count() > 0)
            await pg.wait_for_timeout(1000)
            ok("Decline acknowledged", "abgelehnt" in (await pg.inner_text("#messages")).lower() or "nicht" in (await pg.inner_text("#messages")).lower())
            st = await wait_turn(pg)
            while st == "card":  # further pending proposals block the input by design
                await pg.locator(".confirmation button:not(.primary):not([disabled])").last.click()
                await pg.wait_for_timeout(1500); st = await wait_turn(pg)
        # turn 2: accept everything
        await pg.fill("#message", "Doch, bitte speichern Sie das Ziel Klassenfahrt und meinen Wohngeldbescheid.")
        await pg.click("#send-button")
        accepted = 0
        for _ in range(6):
            st = await wait_turn(pg)
            if st != "card": break
            await pg.locator(".confirmation button.primary:not([disabled])").first.click(); accepted += 1
            await pg.wait_for_timeout(1500)
        ok("Confirmation works", accepted >= 1, f"{accepted} confirmed")
        await pg.wait_for_timeout(1500)
        steps_n = await pg.locator("#steps .step").count()
        ok("Steps view populated", steps_n > 0, f"{steps_n} steps")
        ok("Result summary populated", len((await pg.inner_text("#result")).strip()) > 10, (await pg.inner_text("#result"))[:80])
        await pg.screenshot(path=f"{OUT}/f2-steps.png")
        # tabs
        await pg.click("#tab-plan"); await pg.wait_for_timeout(1200)
        ok("Plan tab selected and network visible", await pg.get_attribute("#tab-plan", "aria-selected") == "true" and await pg.locator("#network canvas").count() > 0)
        await pg.screenshot(path=f"{OUT}/f3-plan.png")
        await pg.keyboard.press("ArrowRight"); await pg.wait_for_timeout(1200)
        ok("Arrow key switches to Graph", await pg.get_attribute("#tab-graph", "aria-selected") == "true")
        await pg.click("#fit"); await pg.click("#scope"); await pg.wait_for_timeout(800); await pg.click("#scope")
        await pg.locator("#node-list summary").click(); await pg.wait_for_timeout(400)
        n_items = await pg.locator("#node-list button, #node-list li").count()
        ok("Node list populated", n_items > 0, str(n_items))
        if n_items: 
            await pg.locator("#node-list button").first.click(); await pg.wait_for_timeout(400)
            ok("Selecting a node shows its details", len((await pg.inner_text("#details")).strip()) > 5)
        await pg.screenshot(path=f"{OUT}/f4-graph.png")
        await pg.click("#tab-steps"); await pg.wait_for_timeout(500)
        # query panel
        await pg.click("#query-toggle"); await pg.wait_for_timeout(500)
        q = await pg.inner_text("#query-panel")
        ok("Query panel shows Cypher", "MATCH" in q and "relate" in q.lower(), q[:60].replace("\n"," "))
        await pg.click("#query-copy"); await pg.wait_for_timeout(300)
        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(300)
        ok("Escape closes the query panel", not await pg.locator("#query-panel").is_visible())
        # copy case id
        await pg.click("#copy"); await pg.wait_for_timeout(300)
        clip = await pg.evaluate("navigator.clipboard.readText()")
        ok("Case ID copied", clip.strip() == case_id)
        # close and reopen
        await pg.click("#close"); await pg.wait_for_timeout(1500)
        ok("Closing the case returns to the start screen", await pg.locator("#start").is_visible())
        await pg.locator("#reopen").evaluate("f => f.closest('details') && (f.closest('details').open = true)")
        await pg.fill("#case-input", case_id); await pg.click("#reopen button[data-text=open]"); 
        await pg.wait_for_selector("#send:not([hidden])", timeout=120000); await pg.wait_for_timeout(2000)
        ok("Reopening restores the step count", await pg.locator("#steps .step").count() == steps_n, f"{await pg.locator('#steps .step').count()} vs {steps_n}")
        # delete
        await pg.click("#delete"); await pg.wait_for_timeout(2000)
        ok("Deleting the case returns to the start screen", await pg.locator("#start").is_visible())
        # crisis
        await pg.uncheck("#save"); await pg.click("#start button[data-text=start]"); await pg.wait_for_selector("#send:not([hidden])", timeout=120000)
        await pg.fill("#message", "Mein Partner hat mich geschlagen und ich habe Angst."); await pg.click("#send-button")
        await wait_turn(pg, 120); await pg.wait_for_timeout(1000)
        msgs = await pg.inner_text("#messages")
        ok("Crisis response shows emergency contacts", "110" in msgs or "116 016" in msgs)
        await pg.screenshot(path=f"{OUT}/f5-crisis.png")
        await ctx.close()
        # mobile
        m = await b.new_context(viewport={"width": 360, "height": 780}, is_mobile=True, has_touch=True)
        mp = await m.new_page(); await mp.goto(URL); await mp.wait_for_selector("#start button[data-text=start]:not([disabled])", timeout=60000)
        await mp.uncheck("#save"); await mp.click("#start button[data-text=start]"); await mp.wait_for_selector("#send:not([hidden])", timeout=120000)
        ok("No horizontal scrolling on mobile", await mp.evaluate("document.documentElement.scrollWidth") <= 360)
        await mp.screenshot(path=f"{OUT}/f6-mobile.png"); await m.close()
        ok("No JavaScript errors in the console", not errors, "; ".join(errors)[:300])
        await b.close()
    fails = [r for r in results if not r[1]]
    print(f"\n{len(results)-len(fails)}/{len(results)} passed")
    return int(bool(fails))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
