// The built extension in a real Chromium, end to end: the content script on a
// (stand-in) Sleeper draft page, the background worker, a websocket to a (stand-in)
// server that sends what the backend's channel really sent, and the panel on the page.
//
//   npm run build:extension && npm run test:e2e
//
// Nothing here reaches the internet: sleeper.com and Sleeper's API are answered by
// the test, and the server is a few lines of Node on 127.0.0.1. Every wait has a
// limit, and the whole run is stopped after two minutes whatever happens.
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { AXE_RULES } from "./audit.mjs";

import { panelOf } from "./panel.mjs";
import { standInServer } from "./server.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const DEFAULT_SERVER = "https://ontheclock-production.up.railway.app";
const AXE = createRequire(import.meta.url).resolve("axe-core/axe.min.js");
const extension = join(root, "dist/extension");
// The recording ends with the draft report the backend sends once a draft is over.
// These tests follow a draft under way, so the stand-in server leaves it out.
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
).filter((message) => message.type !== "report");
const TOKEN = "e2e-token-0123456789";
const WAIT = 20_000;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const { server, hellos, said, dropChannels } = standInServer(recorded, {
    access: { token: TOKEN, account: "tester" },
});

/** Run `expression` as the extension's content script on the page would: in its
 * isolated world, where `chrome.storage` is. */
async function asContentScript(cdp, worlds, extensionId, expression) {
    const world = worlds.findLast(
        (w) => w.auxData?.isDefault === false && w.origin === `chrome-extension://${extensionId}`,
    );
    if (world === undefined) throw new Error("e2e: the content script's world was not found");
    const answer = await cdp.send("Runtime.evaluate", {
        expression,
        contextId: world.id,
        awaitPromise: true,
        returnByValue: true,
    });
    if (answer.exceptionDetails) throw new Error(answer.exceptionDetails.text);
    return answer.result.value;
}

/** The settings page of someone signed in with Google (#1269): Save leaves them signed
 * in, and when the sign-in has ended the page offers one button and keeps the leagues. */
async function signedInSettings(context, extensionId) {
    const session = `ots_${"s".repeat(43)}`;
    const email = "sam@example.test";
    let live = true;
    await context.route(`${DEFAULT_SERVER}/auth/me`, (route) =>
        route.fulfill({ contentType: "application/json", body: JSON.stringify({ google: true }) }),
    );
    await context.route(`${DEFAULT_SERVER}/api/v1/access`, (route) =>
        route.fulfill({
            status: live ? 200 : 401,
            contentType: "application/json",
            body: JSON.stringify(live ? { account: email } : { detail: "no" }),
        }),
    );
    const page = await context.newPage();
    await page.goto(`chrome-extension://${extensionId}/options.html`);
    const signIn = (token) =>
        page.evaluate(
            ([token, email]) => globalThis.chrome.storage.local.set({ token, signedInAs: email }),
            [token, email],
        );
    await signIn(session);
    await page.evaluate(() =>
        globalThis.chrome.storage.local.set({
            espnBackgroundLeagues: [
                { leagueId: "77", season: 2026, teamId: 3, lastSentAt: Date.now() },
            ],
        }),
    );
    const listed = () => page.locator("#espn-leagues li").count();
    await page.reload();
    await page.getByText(`Ready, ${email}.`, { exact: false }).waitFor();
    await page.click("#advanced summary");
    await page.click("#save");
    await page.getByText("Nothing to save: you're signed in as").waitFor();
    check(
        (await page.locator("#signed-in").isVisible()) && (await listed()) === 1,
        "Save with nothing typed keeps the sign-in and the leagues",
    );
    live = false;
    await page.click("#check");
    await page.getByText("Your sign-in has ended. Sign in again.").waitFor();
    check(
        (await page.getByRole("button", { name: "Sign in again" }).isVisible()) &&
            (await page.locator("#signout").isHidden()) &&
            (await page.locator("#signed-in").isHidden()),
        "an ended sign-in offers one button, Sign in again",
    );
    // What signing in again writes: a new session for the same person.
    live = true;
    await signIn(`ots_${"t".repeat(43)}`);
    await page.click("#check");
    await page.getByText(`Ready, ${email}.`, { exact: false }).waitFor();
    check(
        (await page.locator("#signout").isVisible()) && (await listed()) === 1,
        "signing in again as the same person keeps the leagues",
    );
    // Signing out, as before, forgets them; the next checks start with nothing saved.
    await page.click("#signout");
    await page.getByText("Signed out.").waitFor();
    await page.locator("#espn-empty").waitFor();
    check(true, "signing out forgets the leagues");
    check(
        (await page.locator("#signin svg").isVisible()) &&
            (await page.locator("#signin").innerText()).trim() === "Sign in with Google",
        "the Google mark stays on the button after the page has filled itself in",
    );
    await page.close();
}

async function main() {
    check(existsSync(join(extension, "manifest.json")), "the extension has been built");
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const serverUrl = `http://127.0.0.1:${server.address().port}`;
    const profile = mkdtempSync(join(tmpdir(), "ontheclock-e2e-"));
    const executablePath = process.env.OTC_CHROMIUM;
    const context = await chromium.launchPersistentContext(profile, {
        // The full Chromium's headless mode: the old headless shell loads no extensions.
        channel: "chromium",
        headless: true,
        ...(executablePath ? { executablePath } : {}),
        args: [`--disable-extensions-except=${extension}`, `--load-extension=${extension}`],
        viewport: { width: 1440, height: 900 },
    });
    context.setDefaultTimeout(WAIT);
    try {
        const worker =
            context.serviceWorkers()[0] ??
            (await context.waitForEvent("serviceworker", { timeout: WAIT }));
        const extensionId = new URL(worker.url()).host;
        check(extensionId.length > 0, "the background worker started");

        // A first install opens the settings page with a welcome.
        // (The tab can open as about:blank first, so look for it by address.)
        const isSettings = (p) => p.url().includes(`${extensionId}/options.html`);
        for (let i = 0; !context.pages().some(isSettings) && i < 400; i += 1)
            await new Promise((resolve) => setTimeout(resolve, 50));
        const welcome = context.pages().find(isSettings);
        check(welcome !== undefined, "a first install opens the settings page");
        await welcome.getByText("Welcome to Handcuff").waitFor();
        await welcome.getByRole("heading", { name: "What it reads" }).waitFor();
        check(
            (await welcome.getByRole("button", { name: "Sign in with Google" }).isHidden()) &&
                (await welcome.locator("#advanced").isHidden()),
            "a first install opens the settings page with a welcome, and asks before anything",
        );
        await welcome.setViewportSize({ width: 320, height: 700 });
        check(
            await welcome.evaluate(
                () => document.documentElement.scrollWidth <= globalThis.innerWidth,
            ),
            "the step fits 320 px with no sideways scroll",
        );
        await welcome.setViewportSize({ width: 390, height: 844 });
        check(
            await welcome
                .locator("#agree-button")
                .evaluate((b) => b.getBoundingClientRect().bottom <= globalThis.innerHeight),
            "the step and its button fit one phone screen",
        );
        await welcome.evaluate(readFileSync(AXE, "utf8"));
        const first = await welcome.evaluate(() =>
            globalThis.axe.run(document, {
                runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"],
            }),
        );
        check(
            first.violations.length === 0,
            `the first step passes WCAG 2.1 AA (${JSON.stringify(first.violations.map((v) => v.id))})`,
        );
        await welcome.locator("#agree-button").focus();
        await welcome.keyboard.press("Enter");
        await welcome.getByText("Check my setup").waitFor();
        check(true, "agreeing by keyboard shows the sign-in and the rest");
        // The settings page meets the same accessibility rules as the panel (a11y.e2e.mjs).
        await welcome.evaluate(readFileSync(AXE, "utf8"));
        const audit = await welcome.evaluate(
            (rules) => globalThis.axe.run(document, { runOnly: rules }),
            AXE_RULES,
        );
        const small = await welcome.evaluate(() =>
            [...document.querySelectorAll("button, a, summary, input")]
                .map((element) => [element.textContent.trim(), element.getBoundingClientRect()])
                .filter(([, box]) => box.width > 0 && (box.width < 24 || box.height < 24))
                .map(([text]) => text),
        );
        check(
            audit.violations.length === 0 && small.length === 0,
            `the settings page passes WCAG 2.2 AA and the target sizes (${JSON.stringify([
                audit.violations.map((v) => v.id),
                small,
            ])})`,
        );
        await welcome.close();

        // Handcuff's own server without Google sign-in: the page asks for an access
        // key instead of offering a sign-in that would only fail.
        await context.route(`${DEFAULT_SERVER}/auth/me`, (route) =>
            route.fulfill({
                contentType: "application/json",
                body: JSON.stringify({ signedIn: false, google: false }),
            }),
        );
        const keyOnly = await context.newPage();
        await keyOnly.goto(`chrome-extension://${extensionId}/options.html`);
        await keyOnly.getByText("lets people in with an access key").waitFor();
        check(
            (await keyOnly.locator("#signin").isHidden()) &&
                (await keyOnly.locator("#key-quick").isVisible()) &&
                !(await keyOnly.locator("#advanced").evaluate((d) => d.open)),
            "a server without Google sign-in asks for the access key in step 1, not with a Google button",
        );
        await keyOnly.evaluate(readFileSync(AXE, "utf8"));
        const keyAudit = await keyOnly.evaluate(
            (rules) => globalThis.axe.run(document, { runOnly: rules }),
            AXE_RULES,
        );
        check(
            keyAudit.violations.length === 0,
            `the access key settings page passes WCAG 2.2 AA (${JSON.stringify(keyAudit.violations.map((v) => v.id))})`,
        );
        await context.route(`${DEFAULT_SERVER}/healthz`, (route) =>
            route.fulfill({ contentType: "application/json", body: "{}" }),
        );
        await context.route(`${DEFAULT_SERVER}/api/v1/access`, (route) => {
            const ok = route.request().headers().authorization === `Bearer ${TOKEN}`;
            return route.fulfill({
                status: ok ? 200 : 401,
                contentType: "application/json",
                body: JSON.stringify(ok ? { account: "tester", version: "0" } : { detail: "no" }),
            });
        });
        // Save key with the box empty saves nothing.
        await keyOnly.click("#save-key");
        await keyOnly.getByText("Paste your access key first.").waitFor();
        check(true, "Save key with an empty box asks for the key and saves nothing");
        // Pasting the key in step 1 saves it for Handcuff's server and checks it.
        await keyOnly.fill("#key-quick", TOKEN);
        await keyOnly.click("#save-key");
        await keyOnly.getByText("Ready, tester.", { exact: false }).waitFor();
        check(
            (await keyOnly.locator("#key-form").isHidden()) &&
                (await keyOnly.locator("#key-saved").isVisible()),
            "the key pasted in step 1 is saved and checked, and step 1 says a key is in use",
        );
        await keyOnly.click("#advanced summary");
        check(
            (await keyOnly.locator("#token").inputValue()) === TOKEN,
            "the advanced key field then holds the saved key, so saving there keeps it",
        );
        // Clear it again, as the draft page below starts with nothing saved. The check
        // after that save asks for the key, not for a Google sign-in.
        await keyOnly.fill("#token", "");
        await keyOnly.click("#save");
        await keyOnly.getByText("no access key is saved yet").waitFor();
        check(
            !(await keyOnly.locator("#setup-result").textContent()).includes("Google"),
            "saving without a key on that server asks for the key, not for Google",
        );
        await keyOnly.close();
        await signedInSettings(context, extensionId);
        // The routes stay: nothing below may depend on the real server's answers.

        await context.route("https://sleeper.com/**", (route) =>
            route.fulfill({
                contentType: "text/html",
                body: "<!doctype html><html><body><h1>A stand-in draft page</h1></body></html>",
            }),
        );
        // Sleeper's public API, which the panel reads once for an auction's block.
        const sleeperApi = [];
        await context.route("https://api.sleeper.app/**", (route) => {
            const request = route.request();
            sleeperApi.push({ url: request.url(), cookie: request.headers().cookie ?? null });
            return route.fulfill({
                contentType: "application/json",
                headers: { "access-control-allow-origin": "*" },
                body: JSON.stringify({ draft_id: "123", type: "snake", status: "drafting" }),
            });
        });
        const page = await context.newPage();
        const pageErrors = [];
        page.on("pageerror", (error) => pageErrors.push(String(error)));
        const overlay = page.locator("#ontheclock-overlay");
        const cdp = await context.newCDPSession(page);
        const worlds = [];
        cdp.on("Runtime.executionContextCreated", (event) => worlds.push(event.context));
        await cdp.send("Runtime.enable");
        const panel = panelOf(page, cdp);

        // Not a draft page: the extension adds nothing.
        await page.goto("https://sleeper.com/leagues/1");
        await page.waitForTimeout(1500);
        check((await overlay.count()) === 0, "nothing is added to a page that is not a draft");

        // A draft page before anyone signed in: the panel says so, and connects to
        // nothing (Handcuff's own server would only refuse).
        await page.goto("https://sleeper.com/draft/nfl/123");
        await panel.see("Sign in first");
        check(hellos.length === 0, "without settings it connects nowhere");
        for (let i = 0; sleeperApi.length === 0 && i < 200; i += 1) await page.waitForTimeout(25);
        check(
            sleeperApi.length === 1 &&
                /^https:\/\/api\.sleeper\.app\/v1\/draft\/123\?_=\d+$/.test(sleeperApi[0].url) &&
                sleeperApi[0].cookie === null,
            `it reads the draft once from Sleeper's API, fresh and without cookies (${JSON.stringify(sleeperApi)})`,
        );

        // Set it up through the settings page, as a person would.
        const options = await context.newPage();
        await options.goto(`chrome-extension://${extensionId}/options.html`);
        // A server of one's own and a key are under "Another server, or an access key".
        // (It opens by itself when Handcuff's server takes keys only, as above.)
        if (!(await options.locator("#advanced").evaluate((d) => d.open)))
            await options.click("#advanced summary");
        await options.fill("#serverUrl", `${serverUrl}/`);
        await options.fill("#token", TOKEN);
        await options.click("#test");
        await options.getByText("The server answered.").waitFor();
        await options.click("#save");
        await options.locator("#result").getByText("Saved.").waitFor();
        // Saving checks the whole setup: the server lets this key in.
        await options.getByText("Ready, tester.", { exact: false }).waitFor();
        check(true, "the settings page tests and saves a server, and checks the key");
        await options.close();

        // The open draft page picks the new settings up by itself.
        await panel.see("Which team is yours?");
        check(
            hellos.length === 1 &&
                hellos[0].path === "/api/v1/sleeper/drafts/123/channel" &&
                JSON.stringify(hellos[0].hello) === JSON.stringify({ token: TOKEN, report: true }),
            "it asks the server for the draft's board, with the token in the hello",
        );

        // Choose the second team (the recorded messages are for it).
        await panel.click(".otc-picker button", { index: 1 });
        await panel.see("You're on the clock");
        await panel.see("Best pick now");
        await panel.see("Player 2");
        const second = hellos.at(-1)?.hello;
        check(
            hellos.length === 2 &&
                second.slot === 2 &&
                second.advice === true &&
                second.token === TOKEN,
            "choosing a team asks for its predictions and advice",
        );

        await panel.click('[role="tab"]', { text: "Who lasts" });
        await panel.has('[role="table"][aria-label="Chance each player is still available"]');
        await panel.click('[role="tab"]', { text: "Opponents" });
        await panel.see("Team 1");
        check(true, "the three views show");
        // The headings' font comes from the extension's own files, through the worker: the
        // page's rules about where fonts may come from do not matter.
        const fonts = await page.evaluate(() =>
            [...document.fonts]
                .filter((face) => /Barlow Condensed/.test(face.family))
                .map((face) => `${face.weight} ${face.status}`),
        );
        check(
            JSON.stringify(fonts) === JSON.stringify(["600 loaded", "700 loaded"]),
            `the panel's headline font is there (${fonts})`,
        );

        // The player finder: what is typed into it stays in the panel. The page's own
        // listeners (Sleeper has keyboard shortcuts) hear no key at all.
        await panel.click('[role="tab"]', { text: "Advice" });
        await page.evaluate(() => {
            globalThis.keysHeard = 0;
            globalThis.keyLog = [];
            for (const target of [globalThis, document, document.body]) {
                for (const type of ["keydown", "keypress", "keyup", "input"]) {
                    target.addEventListener(type, () => {
                        globalThis.keysHeard += 1;
                        globalThis.keyLog.push(type);
                    });
                }
            }
        });
        await panel.click(".otc-find-open");
        await panel.has(".otc-find-input");
        // Tapping Find puts the cursor in the box, so typing can start at once.
        await panel.hasFocus(".otc-find-input");
        await page.keyboard.type("play", { delay: 20 });
        await panel.see("Matches");
        const typed = await panel.value(".otc-find-input");
        const heard = await page.evaluate(() => globalThis.keysHeard);
        check(typed === "play", `the finder holds what was typed (${typed})`);
        check(
            heard === 0,
            `the page's own listeners hear none of the keys (${heard}: ${await page.evaluate(() => globalThis.keyLog.join())})`,
        );
        await page.keyboard.press("Escape");
        check((await panel.value(".otc-find-input")) === "", "Escape clears the finder");
        await panel.click('[role="tab"]', { text: "Opponents" });

        // The token is nowhere in the page.
        const html = await page.content();
        const shown = await panel.text();
        check(
            shown.includes("Team 1") && !html.includes(TOKEN) && !shown.includes(TOKEN),
            "the token is not in the page",
        );

        // The page's own script cannot reach into the panel.
        const reachable = await overlay.evaluate((host) => host.shadowRoot !== null);
        check(
            (await panel.kind()) === "closed" && !reachable,
            "the panel is closed to the page's script",
        );

        // Nor can a content script read the saved token: only the worker and the
        // settings page can. What the panel remembers is kept apart from it.
        const tokenRead = await asContentScript(
            cdp,
            worlds,
            extensionId,
            `chrome.storage.local.get(["token", "serverUrl"]).then(
                (found) => "read " + JSON.stringify(found),
                (error) => "refused: " + error.message,
            )`,
        );
        check(
            tokenRead.startsWith("refused") && !tokenRead.includes(TOKEN),
            `a content script cannot read the token (${tokenRead})`,
        );
        const remembered = await asContentScript(
            cdp,
            worlds,
            extensionId,
            `chrome.storage.sync.get(null).then((found) => JSON.stringify(found))`,
        );
        check(
            remembered === JSON.stringify({ managers: { 123: "m2" }, slots: { 123: 2 } }),
            "what the panel remembers holds the team, whose it is, and nothing else",
        );

        // Folding away, and the choice being remembered across a reload.
        await panel.click("button", { text: "Collapse panel" });
        await panel.has(".otc-pill");
        await page.reload();
        await panel.has(".otc-pill");
        await panel.click(".otc-pill");
        await panel.see("You're on the clock");
        check(hellos.at(-1)?.hello.slot === 2, "the team and the folded panel are remembered");

        // A pick heard on the draft page's own socket: the server is told to look now.
        // (The panel is folded: it still follows the draft.) The page's socket is one
        // the page makes itself, as Sleeper's does; what it hears is played into it,
        // since nothing here reaches Sleeper.
        const hear = (data) =>
            page.evaluate((text) => {
                globalThis.sleeperSocket ??= new WebSocket("wss://sleeper.com/socket");
                globalThis.sleeperSocket.dispatchEvent(new MessageEvent("message", { data: text }));
            }, JSON.stringify(data));
        await hear({ topic: "draft:123", event: "chat", text: "gl" });
        await hear({ topic: "draft:9", event: "player_picked" });
        await page.waitForTimeout(500);
        check(said.length === 0, "other news on the page's socket says nothing to the server");
        await hear({ topic: "draft:123", event: "player_picked", payload: { pick_no: 3 } });
        for (let i = 0; said.length === 0 && i < 200; i += 1) await page.waitForTimeout(25);
        check(
            said.length === 1 && said[0] === '{"kind":"pickSeen"}',
            `a pick on the page's socket sends the server a bare hint (${JSON.stringify(said)})`,
        );

        // A laptop with the browser zoomed in: 1366 x 650 px at 150%, 175% and 200% is
        // a window of 911 x 433, 781 x 371 and 683 x 325 CSS px. The panel then scrolls
        // as one with the clock pinned in one line, and on your turn the best pick's
        // name and first reason can be scrolled fully into view under it. The same
        // with the connection lost (a notice above the tabs).
        function fit() {
            const root = this.querySelector(".otc");
            const clock = this.querySelector(".otc-clock");
            const name = this.querySelector(".otc-best-name");
            const reason = this.querySelector(".otc-reasons li");
            const tabs = this.querySelector(".otc-tabs");
            const foot = this.querySelector(".otc-foot");
            const top = (element) => Math.round(element.getBoundingClientRect().top);
            const out = {
                lostShown: this.textContent.includes("Connection lost"),
                clockTop: top(clock),
                tabsTop: top(tabs),
                nameTop: top(name),
                footTop: foot === null ? null : top(foot),
                clockPosition: globalThis.getComputedStyle(clock).position,
                rootOverflow: globalThis.getComputedStyle(root).overflowY,
                tall: root.getBoundingClientRect().height,
            };
            root.scrollTop = 0;
            const bottom = root.getBoundingClientRect().bottom;
            const clockBottom = clock.getBoundingClientRect().bottom;
            const nameBox = name.getBoundingClientRect();
            out.nameShownAtRest = nameBox.top >= clockBottom && nameBox.bottom <= bottom;
            root.scrollTop += nameBox.top - clockBottom - 4;
            const after = {
                clock: clock.getBoundingClientRect(),
                name: name.getBoundingClientRect(),
                reason: reason.getBoundingClientRect(),
            };
            out.bothShown =
                Math.abs(after.clock.top - root.getBoundingClientRect().top) <= 2 &&
                parseFloat(globalThis.getComputedStyle(root).scrollPaddingTop) >=
                    after.clock.height &&
                after.clock.bottom <= bottom &&
                after.name.top >= after.clock.bottom &&
                after.reason.bottom <= bottom;
            root.scrollTop = 0;
            return out;
        }
        await panel.click('[role="tab"]', { text: "Advice" });
        await page.setViewportSize({ width: 1366, height: 650 });
        await page.waitForTimeout(300);
        const normal = await panel.evaluate(fit);
        check(
            normal.clockPosition === "static" && normal.rootOverflow === "hidden",
            `at 1366 x 650 the panel is laid out as before (${JSON.stringify(normal)})`,
        );
        for (const [width, height] of [
            [911, 433],
            [781, 371],
            [683, 325],
        ]) {
            await page.setViewportSize({ width, height });
            await page.waitForTimeout(300);
            const seen = await panel.evaluate(fit);
            check(
                seen.clockPosition === "sticky" && seen.bothShown && !seen.lostShown,
                `at ${width} x ${height} the best pick and its first reason scroll into view under the clock (${JSON.stringify(seen)})`,
            );
            if (width === 683) {
                check(
                    seen.nameShownAtRest,
                    `at ${width} x ${height} the best pick's name is on screen without scrolling`,
                );
            }
        }
        // "My team" opens at its title, not at the end of the list.
        await panel.click(".otc-foot");
        await panel.has(".otc-sheet");
        await page.waitForTimeout(200);
        const sheetTop = await panel.evaluate(function () {
            const root = this.querySelector(".otc").getBoundingClientRect();
            const clock = this.querySelector(".otc-clock").getBoundingClientRect();
            const close = this.querySelector(".otc-sheet-head button").getBoundingClientRect();
            return { shown: close.top >= clock.bottom - 1 && close.bottom <= root.bottom };
        });
        check(sheetTop?.shown === true, "the team sheet opens at its title, Close in view");
        await panel.click(".otc-sheet-head button");
        await panel.has(".otc-foot");
        dropChannels();
        for (const [width, height] of [
            [911, 433],
            [781, 371],
            [683, 325],
        ]) {
            await page.setViewportSize({ width, height });
            await panel.see("Connection lost");
            await page.waitForTimeout(300);
            const seen = await panel.evaluate(fit);
            check(
                seen.lostShown && seen.clockPosition === "sticky" && seen.bothShown,
                `at ${width} x ${height} with the connection lost the best pick and its first reason scroll into view under the clock (${JSON.stringify(seen)})`,
            );
        }

        // Leaving the draft takes the panel away.
        await page.evaluate(() => history.pushState({}, "", "/leagues/1"));
        await overlay.waitFor({ state: "detached" });
        check(true, "the panel goes when the page leaves the draft");

        check(
            pageErrors.length === 0,
            `no errors in the page (${pageErrors.join("; ") || "none"})`,
        );
    } finally {
        await context.close();
        server.close();
        rmSync(profile, { recursive: true, force: true });
    }
}

main()
    .then(() => {
        clearTimeout(watchdog);
        console.log("e2e: passed");
    })
    .catch((error) => {
        console.error(error);
        process.exit(1);
    });
