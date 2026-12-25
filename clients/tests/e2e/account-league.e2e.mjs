// A league picked on one device is there on the next (issue #1319): choose it on a laptop,
// sign in on an empty phone, and the League page opens on it.
//
//   npm run build:dashboard && node tests/e2e/account-league.e2e.mjs
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is stopped
// after a minute and a half whatever happens. A slow answer changes nothing either: the
// ESPN league the page then picks by itself is not sent over the account's.
/* global localStorage */
import { existsSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { lineupAdvice } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");

setTimeout(() => {
    console.error("e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000).unref();

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8" };
/** How long the account's answer takes, and the ESPN leagues the server holds. */
let delayMs = 0;
let espnLeagues = [];
/** What the stand-in server keeps with the account. */
let kept = { platform: null, leagueId: null, username: null };

const server = createServer((request, response) => {
    const path = new URL(request.url ?? "/", "http://stand-in").pathname;
    const json = (body, status = 200) => {
        response.writeHead(status, { "content-type": "application/json" });
        response.end(JSON.stringify(body));
    };
    if (path === "/auth/me") return json({ signedIn: true, google: true, admin: false });
    if (path === "/api/v1/account/league") {
        if (request.method !== "PUT") return void setTimeout(() => json(kept), delayMs);
        let text = "";
        request.on("data", (part) => (text += part));
        request.on("end", () => {
            kept = JSON.parse(text);
            response.writeHead(204).end();
        });
        return;
    }
    if (path === "/api/v1/espn/leagues") return json(espnLeagues);
    if (path.startsWith("/api/")) {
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
const errors = [];

/** A new device: its own empty storage and cookies, signed in to the same account. */
async function device(width, height) {
    const context = await browser.newContext({
        viewport: { width, height },
        serviceWorkers: "block",
    });
    context.setDefaultTimeout(15_000);
    const page = await context.newPage();
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(`${origin}/app/league/`);
    return page;
}

try {
    const laptop = await device(1366, 800);
    await laptop.getByLabel("Your Sleeper username").fill("someone");
    await laptop.getByText("Use a league link instead").click();
    await laptop.getByLabel("Sleeper league link or number").fill("123456789012");
    await laptop.getByRole("button", { name: "Use this league" }).click();
    await laptop.locator("section.otl-week").first().waitFor();
    for (let tries = 0; kept.platform === null && tries < 50; tries++) {
        await laptop.waitForTimeout(100);
    }
    check(kept.leagueId === "123456789012", "the laptop's choice is kept with the account");

    const phone = await device(390, 844);
    await phone.locator("section.otl-week").first().waitFor();
    check(
        (await phone.getByLabel("Your Sleeper username").count()) === 0,
        "the empty phone opens on that league without asking",
    );
    delayMs = 3000; // past the page's wait of 2 seconds
    espnLeagues = [
        { leagueId: "24681357", season: 2027, teams: 10, readAt: new Date().toISOString() },
    ];
    const slow = await device(390, 844);
    // The page switches to ESPN and takes its only league without a tap.
    await slow.waitForFunction(() =>
        localStorage.getItem("ontheclock.league.espn.v1")?.includes("24681357"),
    );
    await slow.waitForTimeout(1500);
    check(
        kept.platform === "sleeper" && kept.leagueId === "123456789012",
        "a slow answer: the league the page chose by itself is not sent",
    );
    check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
} finally {
    await browser.close();
    server.close();
}
