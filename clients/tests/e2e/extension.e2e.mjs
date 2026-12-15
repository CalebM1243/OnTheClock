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

const { server, hellos, said } = standInServer(recorded, {
    access: { token: TOKEN, account: "tester" },
});

/** The panel lives in a closed shadow root, which page script (and so Playwright's
 * own locators) cannot enter. The browser's debugging protocol can, as its developer
 * tools can; these few helpers look at the panel and press its buttons through it. */
function panelOf(page, cdp) {
    async function call(body, argument) {
        const { root } = await cdp.send("DOM.getDocument", { depth: -1, pierce: true });
        let shadow = null;
        const walk = (node) => {
            const attributes = node.attributes ?? [];
            const id = attributes[attributes.indexOf("id") + 1];
            if (attributes.includes("id") && id === "ontheclock-overlay") {
                shadow = node.shadowRoots?.[0] ?? null;
            }
            for (const child of node.children ?? []) walk(child);
        };
        walk(root);
        if (shadow === null) return { missing: true };
        const { object } = await cdp.send("DOM.resolveNode", {
            backendNodeId: shadow.backendNodeId,
        });
        const answer = await cdp.send("Runtime.callFunctionOn", {
            objectId: object.objectId,
            functionDeclaration: body.toString(),
            arguments: [{ value: argument ?? null }],
            returnByValue: true,
        });
        if (answer.exceptionDetails) throw new Error(answer.exceptionDetails.text);
        return { kind: shadow.shadowRootType, value: answer.result.value };
    }
    async function until(what, attempt) {
        const end = Date.now() + WAIT;
        for (;;) {
            const found = await attempt().catch(() => undefined);
            if (found !== undefined && found !== null && found !== false) return found;
            if (Date.now() > end) throw new Error(`e2e: waited too long for ${what}`);
            await new Promise((resolve) => setTimeout(resolve, 100));
        }
    }
    /** Where the middle of the first element matching `selector` (and holding
     * `text`, or being the `index`th) is on the screen. */
    function middle({ selector, text, index }) {
        let all = [...this.querySelectorAll(selector)];
        if (text !== null && text !== undefined) {
            all = all.filter(
                (e) => e.getAttribute("aria-label") === text || e.textContent.includes(text),
            );
        }
        const element = all[index ?? 0];
        if (!element) return null;
        element.scrollIntoView({ block: "center" });
        const box = element.getBoundingClientRect();
        if (box.width === 0 || box.height === 0) return null;
        return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
    }
    return {
        kind: async () => (await call(() => null)).kind ?? null,
        text: async () =>
            (
                await call(function () {
                    return [...this.children]
                        .filter((e) => e.localName !== "style")
                        .map((e) => e.textContent)
                        .join(" ");
                })
            ).value ?? "",
        async see(text) {
            await until(`the panel to show "${text}"`, async () =>
                (await this.text()).includes(text),
            );
        },
        async has(selector) {
            await until(`${selector} in the panel`, async () => {
                const answer = await call(function (s) {
                    return this.querySelector(s) !== null;
                }, selector);
                return answer.value === true;
            });
        },
        /** A real click, by the mouse, on an element of the panel. */
        async click(selector, pick = {}) {
            const at = await until(`${selector} to press`, async () => {
                return (await call(middle, { selector, ...pick })).value;
            });
            await page.mouse.click(at.x, at.y);
        },
    };
}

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
        await welcome.getByText("Welcome to OnTheClock").waitFor();
        await welcome.getByText("Check my setup").waitFor();
        check(true, "a first install opens the settings page with a welcome");
        // The settings page meets the same accessibility rules as the panel (a11y.e2e.mjs).
        await welcome.evaluate(readFileSync(AXE, "utf8"));
        const audit = await welcome.evaluate(() =>
            globalThis.axe.run(document, {
                runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"],
            }),
        );
        const small = await welcome.evaluate(() =>
            [...document.querySelectorAll("button, a, summary, input")]
                .map((element) => [element.textContent.trim(), element.getBoundingClientRect()])
                .filter(([, box]) => box.width > 0 && (box.width < 24 || box.height < 24))
                .map(([text]) => text),
        );
        check(
            audit.violations.length === 0 && small.length === 0,
            `the settings page passes WCAG 2.1 AA and the target sizes (${JSON.stringify([
                audit.violations.map((v) => v.id),
                small,
            ])})`,
        );
        await welcome.close();

        // OnTheClock's own server without Google sign-in: the page asks for an access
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
        const keyAudit = await keyOnly.evaluate(() =>
            globalThis.axe.run(document, {
                runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"],
            }),
        );
        check(
            keyAudit.violations.length === 0,
            `the access key settings page passes WCAG 2.1 AA (${JSON.stringify(keyAudit.violations.map((v) => v.id))})`,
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
        // Pasting the key in step 1 saves it for OnTheClock's server and checks it.
        await keyOnly.fill("#key-quick", TOKEN);
        await keyOnly.click("#save-key");
        await keyOnly.getByText("Ready. Connected as tester.", { exact: false }).waitFor();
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
        // nothing (OnTheClock's own server would only refuse).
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
        // (It opens by itself when OnTheClock's server takes keys only, as above.)
        if (!(await options.locator("#advanced").evaluate((d) => d.open)))
            await options.click("#advanced summary");
        await options.fill("#serverUrl", `${serverUrl}/`);
        await options.fill("#token", TOKEN);
        await options.click("#test");
        await options.getByText("The server answered.").waitFor();
        await options.click("#save");
        await options.locator("#result").getByText("Saved.").waitFor();
        // Saving checks the whole setup: the server lets this key in.
        await options.getByText("Ready. Connected as tester.", { exact: false }).waitFor();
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
            remembered === JSON.stringify({ slots: { 123: 2 } }),
            "what the panel remembers holds the team and nothing else",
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
