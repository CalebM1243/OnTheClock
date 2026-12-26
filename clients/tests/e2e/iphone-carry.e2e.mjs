// The league carried into an iPhone's home-screen app (issue #1191), in a real Chromium
// standing in for the iPhone: Safari shows the steps on the Lineup tab, then a second,
// empty browser gets only Safari's cookies (as iOS copies them) and says it was opened
// from the Home Screen.
//
//   npm run build:dashboard && node tests/e2e/iphone-carry.e2e.mjs
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is stopped
// after a minute and a half whatever happens.
/* global localStorage, navigator */
import { existsSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
const WAIT = 15_000;
const IPHONE =
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148";
const KEY = "a-made-up-access-key";
const LEAGUES = {
    sleeper: {
        id: "1179000000000000001",
        saved: {
            "ontheclock.league.v1": JSON.stringify({
                leagueId: "1179000000000000001",
                username: "Some_Manager",
            }),
        },
    },
    espn: {
        id: "24681357",
        saved: {
            "ontheclock.league.platform.v1": "espn",
            "ontheclock.league.espn.v1": "24681357",
        },
    },
};

setTimeout(() => {
    console.error("e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000).unref();

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8" };

/** The dashboard under /app/, signed in by cookie; every API call is noted. */
function standIn(asked) {
    return createServer((request, response) => {
        const url = new URL(request.url ?? "/", "http://stand-in");
        const path = url.pathname;
        const json = (body, status = 200) => {
            response.writeHead(status, { "content-type": "application/json" });
            response.end(JSON.stringify(body));
        };
        const signedIn = (request.headers.cookie ?? "").includes("__Host-otc_session=");
        if (path.startsWith("/api/") || path === "/auth/me") {
            asked.push({ url: request.url, signedIn });
        }
        if (path === "/auth/me") return json({ signedIn, google: true, admin: false });
        if (path === "/api/v1/alerts") {
            return json({
                available: true,
                reason: null,
                publicKey: "BCVxsr7N",
                devices: 0,
                leagues: [],
                allLeagues: null,
                allWaivers: false,
                leftOut: [],
            });
        }
        // The league waits for week 1: a 404 would mean that it is gone (#1549).
        if (path.includes("/leagues/")) {
            return json({ detail: "lineup advice is for the regular season" }, 409);
        }
        let file = join(dashboard, normalize(path.slice("/app".length)));
        if (path.endsWith("/")) file = join(file, "index.html");
        if (path.startsWith("/app/") && file.startsWith(dashboard) && existsSync(file)) {
            response.writeHead(200, {
                "content-type": TYPES[extname(file)] ?? "application/octet-stream",
                "cache-control": "no-cache",
            });
            response.end(readFileSync(file));
            return;
        }
        json({ detail: "Not found" }, 404);
    });
}

async function phone(browser) {
    const context = await browser.newContext({
        viewport: { width: 390, height: 844 },
        hasTouch: true,
        userAgent: IPHONE,
        serviceWorkers: "block",
    });
    context.setDefaultTimeout(WAIT);
    return context;
}

async function carried(browser, origin, asked, platform, key) {
    const league = LEAGUES[platform];
    const safari = await phone(browser);
    await safari.addCookies([
        {
            name: "__Host-otc_session",
            value: "made-up",
            domain: "127.0.0.1",
            path: "/",
            secure: true,
        },
    ]);
    const saved = { ...league.saved };
    if (key !== "") saved["ontheclock.dashboard.v1"] = JSON.stringify({ token: key });
    await safari.addInitScript((entries) => {
        for (const [name, value] of Object.entries(entries)) localStorage.setItem(name, value);
    }, saved);
    const page = await safari.newPage();
    await page.goto(`${origin}/app/league/`);
    await page.getByRole("button", { name: "Lineup", exact: true }).click();
    await page.getByText("only sends alerts to apps on your Home Screen").waitFor();
    await page.waitForFunction(() => document.cookie.includes("otc_carry="));
    const cookies = await safari.cookies(`${origin}/app/league/`);
    check(
        cookies.every((c) => !c.value.includes(KEY)),
        `${platform}: no access key is in a cookie`,
    );
    check(
        cookies.some((c) => c.name === "otc_carry" && c.path === "/app/league/"),
        `${platform}: the steps keep the league in a cookie for the League page`,
    );
    await safari.close();

    const app = await phone(browser);
    await app.addCookies(cookies);
    await app.addInitScript(() => {
        Object.defineProperty(navigator, "standalone", { get: () => true });
    });
    const errors = [];
    const opened = await app.newPage();
    opened.on("pageerror", (error) => errors.push(error.message));
    asked.length = 0;
    await opened.goto(`${origin}/app/league/`);
    await opened.getByRole("button", { name: "Lineup", exact: true }).waitFor();
    await opened.waitForFunction(() => !document.cookie.includes("otc_carry="));
    const until = Date.now() + WAIT;
    while (!asked.some((a) => a.url.includes(league.id)) && Date.now() < until) {
        await opened.waitForTimeout(100);
    }
    check(
        asked.some((a) => a.url.includes(league.id) && a.signedIn),
        `${platform}: the app opens signed in and reads the league from Safari`,
    );
    check(
        (await opened.getByRole("heading", { name: "Choose your league" }).count()) === 0,
        `${platform}: the app doesn't ask for the league again`,
    );
    check(errors.length === 0, `${platform}: no page errors ${errors.join(" | ")}`);
    await app.close();
}

check(existsSync(join(dashboard, "league/index.html")), "the dashboard is built");
const asked = [];
const server = standIn(asked);
await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
const origin = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch(
    process.env.OTC_CHROMIUM ? { executablePath: process.env.OTC_CHROMIUM } : {},
);
try {
    await carried(browser, origin, asked, "sleeper", "");
    await carried(browser, origin, asked, "espn", KEY);
} finally {
    await browser.close();
    server.close();
}
