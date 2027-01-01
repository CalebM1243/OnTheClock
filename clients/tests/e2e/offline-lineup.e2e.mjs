/* global fetch, AbortSignal */
// The lineup on the No signal screen (#2981), in a real Chromium with the real service
// worker: League is opened with a made-up league, the signal goes, and the screen lists the
// lineup with its time; the signal comes back and the page opens; after signing out there is
// none.
//
//   npm run build:dashboard && node tests/e2e/offline-lineup.e2e.mjs [screenshot-dir]
//
// The build is served from 127.0.0.1 under /app/; "no signal" is that server closing every
// connection. Every wait has a limit, and the whole run is stopped after two minutes.
import { mkdirSync } from "node:fs";
import { createServer } from "node:http";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { PHONE, SMALL_PHONE, WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { answerAll, LEAGUE } from "./league-answers.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const shots = process.argv[2];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

/** The built files under /app/ and who is signed in; `state.down` cuts it off. */
async function app() {
    const files = await serve(join(root, "dist/dashboard"));
    const state = { down: false, signedIn: true, email: "a@example.com" };
    const server = createServer(async (request, response) => {
        if (state.down) return request.socket.destroy();
        const url = new URL(request.url, "http://x");
        const json = { "content-type": "application/json" };
        if (url.pathname === "/auth/me") {
            const me = state.signedIn
                ? { google: false, signedIn: true, email: state.email }
                : { google: false, signedIn: false };
            return response.writeHead(200, json).end(JSON.stringify(me));
        }
        if (url.pathname === "/auth/signout") {
            state.signedIn = false;
            return response.writeHead(200, json).end("{}");
        }
        if (!url.pathname.startsWith("/app/")) return response.writeHead(404, json).end("{}");
        const from = `http://127.0.0.1:${files.address().port}${url.pathname.slice(4)}`;
        const answer = await fetch(from, { signal: AbortSignal.timeout(5000) });
        const type = url.pathname.endsWith(".js")
            ? "text/javascript"
            : (answer.headers.get("content-type") ?? "application/octet-stream");
        response.writeHead(answer.status, { "content-type": type, "cache-control": "no-cache" });
        response.end(Buffer.from(await answer.arrayBuffer()));
    });
    await new Promise((done) => server.listen(0, "127.0.0.1", done));
    const stop = () => {
        for (const each of [server, files]) {
            each.close();
            each.closeAllConnections();
        }
    };
    const drop = () => server.closeAllConnections();
    return { base: `http://127.0.0.1:${server.address().port}/app/`, state, stop, drop };
}

const fits = (page) =>
    page.evaluate(() => globalThis.document.scrollingElement.scrollWidth <= globalThis.innerWidth);

const browser = await launchBrowser();
const { base, state, stop, drop } = await app();
if (shots) mkdirSync(shots, { recursive: true });
try {
    for (const [size, device] of [
        ["320", SMALL_PHONE],
        ["390", PHONE],
        ["1440", { viewport: { width: 1440, height: 900 } }],
    ]) {
        for (const colorScheme of ["dark", "light"]) {
            const name = `${size}-${colorScheme}`;
            Object.assign(state, { down: false, signedIn: true, email: "a@example.com" });
            const context = await browser.newContext({ ...device, colorScheme });
            context.setDefaultTimeout(WAIT);
            await context.addInitScript((league) => {
                Object.defineProperty(globalThis.navigator, "standalone", { value: true });
                const store = globalThis.localStorage;
                if (store.getItem("ontheclock.league.v1") === null && !store.getItem("seeded")) {
                    store.setItem("seeded", "1");
                    store.setItem(
                        "ontheclock.league.v1",
                        JSON.stringify({
                            leagueId: league,
                            username: "someone",
                            name: "Office League",
                        }),
                    );
                }
            }, LEAGUE);
            const page = await context.newPage();
            await answerAll(page, false);
            await page.goto(`${base}league/`);
            await page.waitForFunction(() => globalThis.navigator.serviceWorker.controller);
            await page.waitForFunction(() =>
                (globalThis.localStorage.getItem("ontheclock.league.last.v1") ?? "").includes(
                    '"what":"lineup"',
                ),
            );
            await page.waitForFunction(async () =>
                (await globalThis.caches.keys()).some((n) => n.startsWith("otc-offline-")),
            );

            state.down = true;
            drop();
            await page.goto(`${base}league/`);
            await page.getByRole("heading", { name: "No signal" }).waitFor();
            await page.getByRole("heading", { name: "Office League" }).waitFor();
            await page.getByText(/^Week \d+ · As it was at \d/).waitFor();
            const starters = await page.locator("section li").count();
            check(starters >= 5, `${name}: the starters are listed (${starters})`);
            check(await fits(page), `${name}: it fits the screen`);
            if (shots) await page.screenshot({ path: join(shots, `${name}.png`), fullPage: true });

            // Signal back: the page opens by itself.
            state.down = false;
            await context.setOffline(true);
            await context.setOffline(false);
            await page.getByRole("heading", { name: "No signal" }).waitFor({ state: "detached" });
            check(true, `${name}: with the signal back the page opens`);

            // Someone else signs in over the first person, with no sign-out in between: the
            // tap on the sign-in link, then their session, on a page that asks who is here
            // (Draft) and on one that never does (Guide).
            for (const where of ["", "guide/"]) {
                state.email = "a@example.com";
                await page.goto(`${base}league/`);
                await page.waitForFunction(() =>
                    globalThis.localStorage.getItem("ontheclock.account.mark.v1"),
                );
                await page.evaluate(() => {
                    const link = globalThis.document.body.appendChild(
                        globalThis.document.createElement("a"),
                    );
                    link.href = "/auth/google/start?next=%2Fapp%2F";
                    link.addEventListener("click", (event) => event.preventDefault());
                    link.click();
                });
                state.email = "b@example.com";
                await page.goto(`${base}${where}`);
                await page.waitForLoadState("networkidle");
                state.down = true;
                drop();
                await page.goto(`${base}league/`);
                await page.getByRole("heading", { name: "No signal" }).waitFor();
                check(
                    (await page.locator("section").count()) === 0,
                    `${name}: another account on ${where || "draft"} never sees the lineup`,
                );
                state.down = false;
            }

            // Signed out: nothing is shown.
            await page.goto(base);
            await page.getByRole("button", { name: "Sign out" }).click();
            await page.waitForFunction(
                () => globalThis.localStorage.getItem("ontheclock.league.last.v1") === null,
            );
            state.down = true;
            drop();
            await page.goto(`${base}league/`);
            await page.getByRole("heading", { name: "No signal" }).waitFor();
            check((await page.locator("section").count()) === 0, `${name}: signed out, no lineup`);
            await context.close();
        }
    }
    console.log("e2e: offline lineup ok");
} finally {
    await browser.close();
    stop();
    clearTimeout(watchdog);
}
