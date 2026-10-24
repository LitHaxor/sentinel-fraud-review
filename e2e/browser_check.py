"""End-to-end check of the review UI with real mouse and keyboard events in headless Chrome.

    python e2e/browser_check.py --url http://localhost:8000 --out e2e/out
    make e2e URL=http://localhost:8080 OUT=e2e/out PATIENCE=300

It drives the installed Chrome over its debugging protocol (no extra packages), prints one
PASS or FAIL line per check, saves screenshots to --out, and exits non-zero on any FAIL.
--patience is how long to wait for the model (seconds); raise it when the model runs on CPU.
"""

import argparse
import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

import websockets

CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
PORT = 9335
# Set from the command line in __main__.
OUT = "e2e/out"
URL = "http://localhost:8000"
PATIENCE = 90
results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))


class Page:
    def __init__(self, socket):
        self.socket = socket
        self.next_id = 0
        self.errors = []

    async def send(self, method, **params):
        self.next_id += 1
        await self.socket.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        while True:
            message = json.loads(await self.socket.recv())
            if message.get("method") == "Runtime.exceptionThrown":
                self.errors.append(message["params"]["exceptionDetails"].get("text"))
            if (
                message.get("method") == "Runtime.consoleAPICalled"
                and message["params"]["type"] == "error"
            ):
                self.errors.append(str(message["params"]["args"]))
            if message.get("id") == self.next_id:
                return message.get("result", message.get("error"))

    async def js(self, expression):
        result = await self.send(
            "Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True
        )
        return result.get("result", {}).get("value")

    async def wait(self, seconds):
        # Keep reading events (console errors) while waiting.
        end = time.time() + seconds
        while time.time() < end:
            await self.js("1")
            await asyncio.sleep(0.25)

    async def size(self, width, height):
        await self.send(
            "Emulation.setDeviceMetricsOverride",
            width=width,
            height=height,
            deviceScaleFactor=1,
            mobile=width < 600,
        )

    async def shot(self, name, full=False):
        params = {"format": "png"}
        if full:
            params["captureBeyondViewport"] = True
        result = await self.send("Page.captureScreenshot", **params)
        with open(f"{OUT}/{name}.png", "wb") as f:
            f.write(base64.b64decode(result["data"]))
        print("  saved", f"{OUT}/{name}.png")

    async def center(self, selector):
        return await self.js(f"""(() => {{
            const el = document.querySelector({json.dumps(selector)});
            if (!el) return null;
            el.scrollIntoView({{block: 'nearest'}});
            const r = el.getBoundingClientRect();
            return [r.x + r.width / 2, r.y + r.height / 2];
        }})()""")

    async def move(self, x, y):
        await self.send("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)

    async def click(self, selector):
        point = await self.center(selector)
        if point is None:
            return False
        x, y = point
        await self.move(x, y)
        await self.send(
            "Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="left", clickCount=1
        )
        await self.send(
            "Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1
        )
        return True

    async def type(self, text):
        await self.send("Input.insertText", text=text)

    async def key(self, key):
        codes = {"Enter": 13, "ArrowDown": 40, "ArrowUp": 38, "/": 191, "Escape": 27}
        down = {
            "type": "keyDown",
            "key": key,
            "code": key,
            "windowsVirtualKeyCode": codes.get(key, 0),
        }
        if key == "Enter":
            down["text"] = "\r"
        if key == "/":
            down["text"] = "/"
            down["code"] = "Slash"
        await self.send("Input.dispatchKeyEvent", **down)
        await self.send(
            "Input.dispatchKeyEvent",
            type="keyUp",
            key=key,
            code=down["code"],
            windowsVirtualKeyCode=codes.get(key, 0),
        )


def row_with(status):
    return f"""[...document.querySelectorAll('#rows tr')].find(r => r.innerText.includes('{status}'))"""


ROW_VALUES = """(column) => [...document.querySelectorAll('#rows tr')].map(r => r.children[column].innerText.trim())"""


async def wait_for(page, expression, seconds=None):
    if seconds is None:
        seconds = PATIENCE
    for _ in range(int(seconds)):
        if await page.js(expression):
            return True
        await page.wait(1)
    return False


async def main():
    profile = tempfile.mkdtemp()
    chrome = subprocess.Popen(
        [
            CHROME,
            "--headless=new",
            f"--remote-debugging-port={PORT}",
            f"--user-data-dir={profile}",
            "--window-size=1440,900",
            "--no-first-run",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(50):
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
                break
            except Exception:
                time.sleep(0.2)
        target = next(t for t in targets if t["type"] == "page")
        async with websockets.connect(
            target["webSocketDebuggerUrl"], max_size=50_000_000
        ) as socket:
            page = Page(socket)
            await page.send("Page.enable")
            await page.send("Runtime.enable")
            await page.size(1440, 900)
            await page.send("Page.navigate", url=URL)
            await page.wait(5)

            # --- page and icons ---
            check(
                "websocket is live",
                "live" in await page.js("document.getElementById('socket').innerText"),
            )
            check("rows render", await page.js("document.querySelectorAll('#rows tr').length") > 0)
            check(
                "desktop page fits the window",
                not await page.js("document.documentElement.scrollHeight > innerHeight + 1"),
            )
            icon_font = await page.js(
                "getComputedStyle(document.querySelector('.ph'), '::before').fontFamily"
            )
            check("icon font loaded", "Phosphor" in (icon_font or ""), icon_font)
            check(
                "IBM Plex loaded", await page.js("document.fonts.check('13px \"IBM Plex Sans\"')")
            )
            check(
                "risk tape has bars",
                await page.js("document.querySelectorAll('#tape button').length") > 0,
            )
            await page.move(1300, 400)
            await page.shot("v3_1_feed")

            # --- sorting ---
            await page.move(200, 400)
            await page.click("[data-sort=amount]")
            await page.wait(0.3)
            amounts = [
                float(a.replace("$", "").replace(",", ""))
                for a in await page.js(f"({ROW_VALUES})(4)")
            ]
            check(
                "sort by amount, largest first",
                amounts == sorted(amounts, reverse=True),
                str(amounts[:4]),
            )
            await page.click("[data-sort=amount]")
            await page.wait(0.3)
            amounts = [
                float(a.replace("$", "").replace(",", ""))
                for a in await page.js(f"({ROW_VALUES})(4)")
            ]
            check(
                "sort by amount again, smallest first", amounts == sorted(amounts), str(amounts[:4])
            )
            check(
                "header says how it is sorted",
                await page.js(
                    "document.querySelector('th[aria-sort=ascending] [data-sort=amount]') !== null"
                ),
            )
            await page.click("[data-sort=time]")

            # --- search ---
            card = await page.js("document.querySelector('#rows tr').children[1].innerText.trim()")
            await page.move(1300, 400)
            await page.key("/")
            check(
                "/ focuses the search box", await page.js("document.activeElement.id") == "search"
            )
            await page.type(card)
            await page.wait(0.3)
            cards = await page.js(f"({ROW_VALUES})(1)")
            check(
                "search keeps only that card",
                len(cards) > 0 and set(cards) == {card},
                f"{card}: {len(cards)} rows",
            )
            await page.key("Escape")
            await page.wait(0.3)
            check(
                "Escape clears the search",
                await page.js("document.getElementById('search').value") == "",
            )

            # --- category filter ---
            category = await page.js(
                "document.querySelector('#rows tr').children[3].innerText.trim()"
            )
            key = await page.js(
                f"[...document.querySelectorAll('#category option')].find(o => o.text === {json.dumps(category)}).value"
            )
            await page.js(
                f"(() => {{ const s = document.getElementById('category'); s.value = {json.dumps(key)}; s.dispatchEvent(new Event('change')); }})()"
            )
            await page.wait(0.3)
            shown = await page.js(f"({ROW_VALUES})(3)")
            check(
                "category filter keeps one category",
                len(shown) > 0 and set(shown) == {category},
                f"{category}: {len(shown)}",
            )
            check(
                "clear filters appears",
                not await page.js("document.getElementById('clear-filters').hidden"),
            )
            await page.click("#clear-filters")
            await page.wait(0.3)

            # --- wait for a held transaction with its review card ---
            got_held = await wait_for(page, f"!!({row_with('On hold')})")
            check("a held transaction arrived", got_held)
            await page.click("[data-status=open]")
            await page.wait(0.3)
            statuses = await page.js(f"({ROW_VALUES})(6)")
            check(
                "Needs review filter shows only open ones",
                len(statuses) > 0 and set(statuses) <= {"On hold", "Verifying"},
                str(set(statuses)),
            )
            await page.click("[data-status=all]")
            await page.wait(0.3)

            await page.js(f"{row_with('On hold')}.setAttribute('id', 'pick-held')")
            await page.click("#pick-held")
            check(
                "clicking a row focuses the chat box",
                await page.js("document.activeElement.id") == "chat-input",
            )
            got_card = await wait_for(page, "!!document.querySelector('[data-answer]')")
            check("agent posts a decision card in the chat", got_card)
            check(
                "review bubble says why it was held",
                await page.js(
                    "document.getElementById('review').innerText.includes('Why it was held')"
                ),
            )
            check(
                "decision card is on screen",
                await page.js(
                    "(() => { const b = document.querySelector('[data-answer]'); const r = b.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"
                ),
            )
            await page.move(1300, 200)
            await page.shot("v3_2_held_card")

            # --- typing survives the stream; expanded guideline stays open ---
            await page.click("#review details summary")
            await page.click("#chat-input")
            await page.type("draft that should survive")
            await page.move(1300, 120)
            await page.wait(6)
            check(
                "typed text survives 6 s of stream",
                await page.js("document.getElementById('chat-input').value")
                == "draft that should survive",
            )
            check(
                "expanded guideline stays open",
                await page.js("document.querySelector('#review details').open"),
            )
            await page.js("document.getElementById('chat-input').value = ''")

            # --- follow-up question with Enter: the agent offers a card, the admin dismisses it ---
            await page.click("#chat-input")
            await page.type("Should I block the card?")
            await page.key("Enter")
            await page.wait(0.3)
            check(
                "input clears after sending",
                await page.js("document.getElementById('chat-input').value") == "",
            )
            check(
                "your question is on screen",
                await page.js(
                    "(() => { const b = [...document.querySelectorAll('#chat-log [data-role=human]')].pop(); const r = b.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"
                ),
            )
            check(
                "question shows as a human bubble",
                "Should I block the card?"
                in (
                    await page.js(
                        "[...document.querySelectorAll('#chat-log [data-role=human]')].map(b => b.innerText).join(' ')"
                    )
                    or ""
                ),
            )
            got_reply = await wait_for(
                page,
                "!document.querySelector('[data-typing]') && document.querySelectorAll('[data-action=dismiss]').length === 1",
            )
            check("agent replies with a block card that can be dismissed", got_reply)
            await page.shot("v3_3_followup_card")
            await page.click("[data-action=dismiss]")
            got_event = await wait_for(
                page,
                "document.getElementById('chat-log').innerText.includes('You dismissed the suggestion.')",
                10,
            )
            check(
                "dismiss logs an event and keeps the case open",
                got_event
                and "On hold" in await page.js("document.getElementById('panel-head').innerText"),
            )

            # --- approve the review card's verification option, then answer the follow-up ---
            await page.click("[data-answer='0'][data-action=request_verification]")
            got_follow = await wait_for(
                page,
                "document.getElementById('panel-head').innerText.includes('Verifying') && !!document.querySelector('[data-action=block][data-answer]')",
                10,
            )
            check(
                "request verification moves to Verifying and asks what the customer said",
                got_follow,
            )
            await page.shot("v3_4_verifying")
            note_box = await page.js("!!document.querySelector('[data-note-for]')")
            if note_box:
                await page.click("[data-note-for]")
                await page.type("customer did not recognise it")
            await page.click("[data-action=block][data-answer]")
            got_blocked = await wait_for(
                page, "document.getElementById('panel-head').innerText.includes('Blocked')", 10
            )
            check("customer denied: card blocked", got_blocked)
            check(
                "note is in the chat log",
                "customer did not recognise it"
                in await page.js("document.getElementById('chat-log').innerText"),
            )
            check(
                "no open decision cards remain",
                await page.js("document.querySelectorAll('[data-answer]').length") == 0,
            )
            await page.shot("v3_5_blocked")

            # --- approved transaction: chat works, no decision card ---
            await page.js(f"{row_with('Approved')}.setAttribute('id', 'pick-approved')")
            await page.click("#pick-approved")
            await page.wait(0.3)
            await page.click("#suggestions button")
            got_answer = await wait_for(
                page,
                "!document.querySelector('[data-typing]') && document.querySelectorAll('#chat-log [data-role=agent]').length === 1",
            )
            check("agent answers about an approved transaction", got_answer)
            await page.shot("v3_6_approved_chat")

            # --- the decide bar is always there for an open case ---
            check(
                "a second held transaction arrived",
                await wait_for(page, f"!!({row_with('On hold')})"),
            )
            await page.js(f"{row_with('On hold')}.setAttribute('id', 'pick-held-2')")
            await page.click("#pick-held-2")
            await page.wait(0.3)
            check(
                "decide bar shows for an open case",
                not await page.js("document.getElementById('decide-bar').hidden"),
            )
            check(
                "decide bar is on screen",
                await page.js(
                    "(() => { const r = document.getElementById('decide-bar').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"
                ),
            )
            await page.click("[data-decide=release]")
            got_released = await wait_for(
                page, "document.getElementById('panel-head').innerText.includes('Released')", 10
            )
            check("decide bar Release releases it", got_released)
            check(
                "decide bar hides once decided",
                await page.js("document.getElementById('decide-bar').hidden"),
            )
            check(
                "decision is logged in the chat",
                "You released this transaction."
                in await page.js("document.getElementById('chat-log').innerText"),
            )
            await page.shot("v4_decide_bar_done")

            # --- keyboard: arrow keys move through rows and open them ---
            await page.js("document.querySelector('#rows tr').focus()")
            first = await page.js("document.querySelector('#rows tr').dataset.id")
            await page.key("ArrowDown")
            await page.wait(0.3)
            focused = await page.js("document.activeElement.dataset.id")
            selected = await page.js(
                "document.querySelector('#rows tr[aria-selected=true]')?.dataset.id"
            )
            check(
                "arrow down moves to the next row and opens it",
                focused == selected and focused != first,
            )

            # --- tape click opens that transaction ---
            last_bar = await page.js("document.querySelector('#tape button:last-child').dataset.id")
            await page.click("#tape button:last-child")
            await page.wait(0.3)
            check(
                "clicking a tape bar opens that transaction",
                await page.js("document.querySelector('#rows tr[aria-selected=true]')?.dataset.id")
                == last_bar,
            )

            # --- the list holds still while pointed at ---
            point = await page.center("#rows tr:nth-child(3)")
            await page.move(*point)
            first_before = await page.js("document.querySelector('#rows tr').dataset.id")
            await page.wait(6)
            check(
                "list holds still while pointed at",
                first_before == await page.js("document.querySelector('#rows tr').dataset.id"),
            )
            await page.move(1300, 120)
            await page.wait(0.5)

            # --- export ---
            csv = await page.js(
                """(() => { let out = null; const orig = URL.createObjectURL; URL.createObjectURL = (blob) => { out = blob; return 'blob:x'; };
                document.getElementById('export').click(); URL.createObjectURL = orig; return out ? out.text() : null; })()"""
            )
            check(
                "CSV export has a header and rows",
                bool(csv) and csv.startswith("txn_id,time,card_id") and csv.count("\n") >= 1,
            )

            # --- other sizes ---
            await page.size(1280, 720)
            await page.wait(1)
            await page.shot("v3_7_laptop")
            await page.size(390, 844)
            await page.wait(1)
            check(
                "no sideways page scroll on a phone",
                not await page.js("document.documentElement.scrollWidth > innerWidth"),
            )
            await page.shot("v3_8_phone")

            check("no console errors", not page.errors, "; ".join(page.errors[:3]))
    finally:
        chrome.kill()

    failed = [name for name, ok in results if not ok]
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    return len(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="End-to-end browser check of the review UI")
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--out", default="e2e/out")
    parser.add_argument("--patience", type=int, default=90)
    args = parser.parse_args()
    URL = args.url
    OUT = args.out
    PATIENCE = args.patience
    os.makedirs(OUT, exist_ok=True)
    sys.exit(1 if asyncio.run(main()) else 0)
