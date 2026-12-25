// "Add it to your Home Screen" (issues #1192, #1431) on a phone-sized screen in a real Chromium:
// no row signed out, the row under the best lineup once the answer is in, its steps behind a
// tap, the browser's install event behind its button, and the x staying gone after a reload.
//
//   npm run build:dashboard && node tests/e2e/keep-on-phone.e2e.mjs
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is stopped
// after a minute and a half whatever happens.
/* global window, localStorage */
import { existsSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { lineupAdvice } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
const SHOTS = process.env.OTC_SHOTS;

setTimeout(() => {
    console.error("e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000).unref();

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8" };
let signedIn = false;

const server = createServer((request, response) => {
    const path = new URL(request.url ?? "/", "http://stand-in").pathname;
    const json = (body, status = 200) => {
        response.writeHead(status, { "content-type": "application/json" });
        response.end(JSON.stringify(body));
    };
    if (path === "/auth/me") return json({ signedIn, google: true, admin: false });
    if (path.startsWith("/api/")) {
        if (!signedIn) return json({ detail: "Sign in" }, 401);
        if (path.includes("lineup")) return json(lineupAdvice());
        // A league read that 404s means the league is gone (#1549): these are only missing here.
        if (path.includes("/leagues/")) return json({ detail: "Down" }, 503);
        return json({ detail: "Not found" }, 404);
    }
    let file = join(dashboard, normalize(path.slice("/app".length)));
    if (path.endsWith("/")) file = join(file, "index.html");
    if (path.startsWith("/app/") && file.startsWith(dashboard) && existsSync(file)) {
        response.writeHead(200, {
            "content-type": TYPES[extname(file)] ?? "application/octet-stream",
        });
        response.end(readFileSync(file));
        return;
    }
    json({ detail: "Not found" }, 404);
});

check(existsSync(join(dashboard, "league/index.html")), "the dashboard is built");
await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
const origin = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);
try {
    for (const scheme of ["dark", "light"]) {
        signedIn = false;
        const context = await browser.newContext({
            viewport: { width: 390, height: 844 },
            deviceScaleFactor: 2,
            hasTouch: true,
            isMobile: true,
            colorScheme: scheme,
            serviceWorkers: "block",
        });
        context.setDefaultTimeout(15_000);
        // A Friday: the row rests while Sunday's and Monday's games are on.
        await context.clock.setFixedTime(new Date("2026-12-18T17:00:00Z"));
        await context.addInitScript(() => {
            localStorage.setItem(
                "ontheclock.league.v1",
                JSON.stringify({ leagueId: "123456789012", username: "someone" }),
            );
        });
        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        const card = page.getByRole("heading", { name: "Add it to your Home Screen" });
        await page.goto(`${origin}/app/league/`);
        await page.getByText("Sign in with Google").first().waitFor();
        check((await card.count()) === 0, `${scheme}: signed out, no card`);
        signedIn = true;
        await page.reload();
        await card.waitFor();
        // A phone leaves the starters out while there are moves to make before the first kickoff.
        const list = await page.locator("section.otl-week").boundingBox();
        const box = await page.locator("section.otl-keep").boundingBox();
        check(box.y >= list.y + list.height, `${scheme}: the row is under what there is to do`);
        check(box.height <= 80, `${scheme}: it is one row`);
        const x = page.getByRole("button", { name: "Don't show this again" });
        const target = await x.boundingBox();
        check(target.width >= 44 && target.height >= 44, `${scheme}: the x is 44 px`);
        const opener = page.getByRole("button", { name: "Add it to your Home Screen" });
        await opener.click();
        await page.getByText("Open the browser's menu").waitFor();
        await opener.click();
        check(
            (await page.getByText("Open the browser's menu").count()) === 0,
            `${scheme}: a tap opens and closes the steps`,
        );
        await page.evaluate(() => {
            const event = new Event("beforeinstallprompt", { cancelable: true });
            event.prompt = () => Promise.resolve();
            event.userChoice = new Promise(() => {});
            window.dispatchEvent(event);
        });
        const add = page.getByRole("button", { name: "Add", exact: true });
        await add.waitFor();
        check((await add.boundingBox()).height >= 44, `${scheme}: the button is 44 px high`);
        if (SHOTS) {
            await page
                .locator("section.otl-keep")
                .screenshot({ path: `${SHOTS}/keep-${scheme}.png` });
        }
        await page.setViewportSize({ width: 320, height: 700 });
        const wide = await page.evaluate(
            () => window.document.documentElement.scrollWidth > window.innerWidth,
        );
        check(!wide, `${scheme}: no sideways scroll at 320 px`);
        await page.getByRole("button", { name: "Don't show this again" }).click();
        await page.reload();
        await page.locator("section.otl-week").waitFor();
        await page.waitForTimeout(500);
        check((await card.count()) === 0, `${scheme}: the x stays after a reload`);
        check(errors.length === 0, `${scheme}: no page errors ${errors.join(" | ")}`);
        await context.close();
    }
} finally {
    await browser.close();
    server.close();
}
