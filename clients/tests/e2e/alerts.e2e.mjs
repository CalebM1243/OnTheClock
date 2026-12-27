// Phone alerts on a phone-sized screen in a real Chromium: the built League page served
// under /app/ with the backend's CSP, the real service worker, a push delivered into it,
// and the tap. The browser's push service can't be reached from a test, so only
// `pushManager.subscribe` is stood in for.
//
//   npm run build:dashboard && node tests/e2e/alerts.e2e.mjs
//
// Nothing here reaches the internet. Every wait has a limit, and the whole run is
// stopped after a minute and a half whatever happens.
// These run in the page or the worker, not in Node.
/* global localStorage, navigator, NotificationEvent, PushManager */
import { existsSync, readFileSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

import { themeInitHash } from "../../scripts/theme-init-plugin.mjs";

import { chromium } from "playwright-core";

const root = fileURLToPath(new URL("../..", import.meta.url));
const dashboard = join(root, "dist/dashboard");
/** A P-256 public key (RFC 8291's example), as the server's would be. */
const KEY =
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4";
const WAIT = 15_000;
const SHOTS = process.env.OTC_SHOTS;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after 90 seconds, giving up");
    process.exit(2);
}, 90_000);

function check(ok, what) {
    if (!ok) throw new Error(`e2e: ${what}`);
    console.log(`ok: ${what}`);
}

const TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".png": "image/png",
    ".woff2": "font/woff2",
    ".webmanifest": "application/manifest+json",
};
/** As api/web.py sends it. */
const CSP =
    `default-src 'none'; script-src 'self' '${themeInitHash()}'; connect-src 'self'; img-src 'self' data:; ` +
    "style-src 'unsafe-inline'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; " +
    "manifest-src 'self'; worker-src 'self'";

/** An account page's answer, and two weeks of messages: one still due that no phone took,
 * one past. */
const ACCOUNT = {
    name: "jake",
    signIn: "google",
    email: "jake@example.com",
    createdAt: "2026-12-01T10:00:00Z",
    lastSeenAt: "2026-12-14T22:00:00Z",
    sessions: [],
    kept: [],
};
const now = Math.floor(Date.now() / 1000);
const MESSAGES = [
    {
        at: now - 600,
        kind: "kickoff",
        title: "Fix your lineup by 1:00 PM",
        body: "Made-up Falcons: Sam Sample is out. Start Alex Example (+8.4).",
        url: "/app/league/#lineup/sleeper/123456789012/someone",
        until: now + 3600,
        sent: false,
    },
    {
        at: now - 3 * 86400,
        kind: "waivers",
        title: "Waivers before kickoff",
        body: "Add Pat Placeholder, drop Lee Filler (+2.1 a week).",
        url: "/app/league/#waivers/sleeper/123456789012/someone",
        until: now - 3 * 86400 + 3600,
        sent: true,
    },
];

/** The dashboard under /app/ and the alert routes, as the backend answers them. */
function standIn(asked) {
    const held = new Set();
    let all = null;
    let leagues = [];
    let messages = MESSAGES;
    return createServer((request, response) => {
        const path = new URL(request.url ?? "/", "http://stand-in").pathname;
        const json = (body, status = 200) => {
            response.writeHead(status, { "content-type": "application/json" });
            response.end(JSON.stringify(body));
        };
        if (path === "/api/v1/account") return void json(ACCOUNT);
        if (path === "/api/v1/alerts/messages") {
            asked.push({ route: `${request.method} /messages`, body: null });
            if (request.method === "DELETE") messages = [];
            return void json({ messages });
        }
        if (path.startsWith("/api/v1/alerts")) {
            let text = "";
            request.on("data", (chunk) => (text += chunk));
            request.on("end", () => {
                const route = path.slice("/api/v1/alerts".length);
                const body = text === "" ? null : JSON.parse(text);
                asked.push({ route, body });
                if (route === "/devices") held.add(body.endpoint);
                if (route === "/devices/remove") held.delete(body.endpoint);
                if (route === "/all") all = body.on;
                if (route === "/leagues")
                    leagues = body.on
                        ? [{ ...body, found: false, waivers: false, recap: false, muted: false }]
                        : [];
                json(
                    route === ""
                        ? {
                              available: true,
                              reason: null,
                              publicKey: KEY,
                              devices: held.size,
                              leagues,
                              allLeagues: all,
                              allWaivers: false,
                              leftOut: [],
                          }
                        : route === "/test"
                          ? { sent: true }
                          : route === "/devices/check"
                            ? { kept: held.has(body.endpoint) }
                            : { devices: held.size, leagues, on: all, found: 0, leftOut: [] },
                );
            });
            return;
        }
        if (path.startsWith("/api/")) asked.push({ route: path, body: null });
        if (path.startsWith("/app/")) {
            let file = join(dashboard, normalize(path.slice("/app".length)));
            if (path.endsWith("/")) file = join(file, "index.html");
            if (file.startsWith(dashboard) && existsSync(file)) {
                response.writeHead(200, {
                    "content-type": TYPES[extname(file)] ?? "application/octet-stream",
                    "content-security-policy": CSP,
                    "cache-control": "no-cache",
                });
                response.end(readFileSync(file));
                return;
            }
        }
        // The league waits for week 1: a 404 would mean it is gone (#1549), and a lineup that
        // fails takes the alerts card with it (#1551).
        if (path.startsWith("/api/v1/sleeper/leagues/"))
            return void json({ detail: "lineup advice is for the regular season" }, 409);
        json({ detail: "Not found" }, 404);
    });
}

/** A Sleeper league already picked, and a push service that is stood in for. */
function prepare() {
    if (localStorage.getItem("ontheclock.league.v1") === null) {
        localStorage.setItem(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: "123456789012", username: "someone" }),
        );
    }
    let subscription = null;
    PushManager.prototype.subscribe = function (options) {
        const key = options.applicationServerKey;
        subscription = {
            options: { applicationServerKey: key.buffer ?? key },
            toJSON: () => ({
                endpoint: "https://web.push.apple.com/e2e",
                keys: { p256dh: "p", auth: "a" },
            }),
            unsubscribe: () => {
                subscription = null;
                return Promise.resolve(true);
            },
        };
        return Promise.resolve(subscription);
    };
    PushManager.prototype.getSubscription = () => Promise.resolve(subscription);
}

/** The title of the notification shown, once there is one. `push` sends the message,
 * and sends it again while nothing shows: a worker the browser has just stopped can miss
 * the first one (the tag makes a repeat replace, not add). */
async function notified(page, push) {
    const until = Date.now() + WAIT;
    for (let tries = 0; Date.now() < until; tries += 1) {
        if (tries % 20 === 0) await push();
        const title = await page.evaluate(async () => {
            const registration = await navigator.serviceWorker.getRegistration("../");
            const [note] = await registration.getNotifications();
            return note?.title ?? null;
        });
        if (title !== null) return title;
        await new Promise((again) => setTimeout(again, 100));
    }
    return null;
}

/** A lineup with nothing to do, saying an alert just reached no phone. */
const LINEUP = {
    week: 16,
    team: "Made-up Lambs",
    opponent: "Made-up Rams",
    autoSubs: [],
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: true,
    oddsSet: 0.65,
    oddsBest: 0.65,
    oddsIfTheyFix: null,
    pointsSet: 96.4,
    pointsBest: 96.4,
    weeklySource: "sleeper",
    opponentPoints: 90.1,
    holes: [],
    changes: [],
    upside: null,
    closeCalls: [],
    best: [],
    projectionsAt: null,
    rainPending: false,
    missedAlertAt: now,
};

/** This week says so, where it can be seen. */
async function said(page, origin, what) {
    await page.route("**/api/v1/sleeper/leagues/*/lineup*", (route) =>
        route.fulfill({ contentType: "application/json", body: JSON.stringify(LINEUP) }),
    );
    await page.route("**/api/v1/sleeper/leagues/*/waivers*", (route) =>
        route.fulfill({ status: 500, contentType: "application/json", body: "{}" }),
    );
    await page.addInitScript(prepare);
    await page.goto(`${origin}/app/league/#week`);
    const line = page.locator(".otl-missed");
    await line.waitFor();
    // Not only in the page: a rule for the notices above once shrank it to a pixel.
    check((await line.boundingBox()).height > 10, `This week says it on a ${what}`);
}

/** The account page's list of messages, on a phone and a laptop, light and dark. */
async function read(browser, origin) {
    const screens = [
        ["phone", { width: 390, height: 844 }, 2],
        ["laptop", { width: 1366, height: 768 }, 1],
    ];
    for (const [name, viewport, deviceScaleFactor] of screens)
        for (const colorScheme of ["dark", "light"]) {
            const context = await browser.newContext({ viewport, deviceScaleFactor, colorScheme });
            context.setDefaultTimeout(WAIT);
            await said(await context.newPage(), origin, `${colorScheme} ${name}`);
            const page = await context.newPage();
            await page.goto(`${origin}/app/account/#alert-messages`);
            await page.getByText("Sam Sample is out").waitFor();
            await page.getByText("Not delivered.").waitFor();
            await page.getByText(/^before kickoff, /).waitFor();
            const wide = await page.evaluate(
                () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
            );
            check(wide <= 0, `the list fits a ${colorScheme} ${name} screen`);
            if (SHOTS)
                await page
                    .locator("#alert-messages")
                    .screenshot({ path: join(SHOTS, `messages-${name}-${colorScheme}.png`) });
            if (name === "laptop" && colorScheme === "light") {
                await page.getByRole("button", { name: "Delete these messages" }).click();
                await page.getByText("Nothing yet.").waitFor();
            }
            await context.close();
        }
}

async function main() {
    check(existsSync(join(dashboard, "sw.js")), "the dashboard is built, with its worker");
    const asked = [];
    const server = standIn(asked);
    await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
    const origin = `http://127.0.0.1:${server.address().port}`;
    // "chromium" is the full browser: the headless shell has no notifications.
    const browser = await chromium.launch(
        process.env.OTC_CHROMIUM
            ? { executablePath: process.env.OTC_CHROMIUM }
            : { channel: "chromium" },
    );
    try {
        const context = await browser.newContext({
            viewport: { width: 390, height: 844 },
            deviceScaleFactor: 2,
            hasTouch: true,
        });
        await context.grantPermissions(["notifications"], { origin });
        context.setDefaultTimeout(WAIT);
        const page = await context.newPage();
        await page.addInitScript(prepare);
        const errors = [];
        page.on("pageerror", (error) => errors.push(error.message));
        page.on("console", (m) => {
            if (m.text().includes("Content Security Policy")) errors.push(m.text());
        });
        const devtools = await context.newCDPSession(page);
        let registrationId;
        devtools.on("ServiceWorker.workerRegistrationUpdated", ({ registrations }) => {
            registrationId = registrations.find((r) => !r.isDeleted)?.registrationId;
        });
        await devtools.send("ServiceWorker.enable");

        await page.goto(`${origin}/app/league/`);
        await page.getByRole("button", { name: "Lineup", exact: true }).click();
        await page.getByRole("button", { name: "Turn on alerts" }).click();
        // One tap is enough: alerts for every league are on without ticking anything.
        await page.getByRole("checkbox", { name: /before kickoff/ }).waitFor();
        check(
            asked.some((a) => a.route === "/all" && a.body.on === true),
            "one tap on Turn on alerts switches alerts on for every league",
        );
        await page.getByRole("checkbox", { name: /before kickoff/ }).check();
        await page.getByRole("button", { name: "Send a test alert" }).click();
        await page.getByText("Sent. It should arrive").waitFor();
        check(
            asked.some((a) => a.route === "/test" && a.body.endpoint.endsWith("/e2e")),
            "turning on keeps this phone, and the test names it",
        );
        check(
            asked.some((a) => a.route === "/leagues" && a.body.on === true),
            "the league is switched on",
        );
        // The server's test alert, delivered as the push service would: the page hears of it.
        await devtools.send("ServiceWorker.deliverPushMessage", {
            origin,
            registrationId,
            data: JSON.stringify({ title: "Test", body: "Test", tag: "test" }),
        });
        await page.getByText("It arrived.").waitFor();
        check(true, "the page says the test alert arrived");
        await page.evaluate(async () => {
            const registration = await navigator.serviceWorker.getRegistration("../");
            for (const note of await registration.getNotifications()) note.close();
        });
        if (SHOTS) {
            await page.locator(".otl-alerts").screenshot({ path: join(SHOTS, "alerts-on.png") });
        }

        const manifest = await devtools.send("Page.getAppManifest");
        check(
            manifest.errors.length === 0 && manifest.url.endsWith("/app/manifest.webmanifest"),
            "the home-screen manifest is read without errors",
        );

        // A push arrives while the page shows another tab.
        await page.getByRole("button", { name: "Waivers" }).click();
        const push = () =>
            devtools.send("ServiceWorker.deliverPushMessage", {
                origin,
                registrationId,
                data: JSON.stringify({
                    title: "Kickoff soon",
                    body: "Test",
                    tag: "e2e",
                    url: "/app/league/#lineup",
                }),
            });
        check(
            (await notified(page, push)) === "Kickoff soon",
            "the service worker shows the pushed notification",
        );
        // Asked for after the push: the browser may have restarted the worker for it.
        const [worker] = context.serviceWorkers();

        await worker.evaluate(async () => {
            const [notification] = await self.registration.getNotifications();
            self.dispatchEvent(new NotificationEvent("notificationclick", { notification }));
        });
        await page.locator(".otl-alerts").waitFor();
        check(true, "a tap opens the Lineup tab");
        check(
            (await page.locator('.otl-alerts a[href="/app/account/#alerts"]').count()) === 1,
            "the other alerts are chosen on the account page",
        );
        if (SHOTS) {
            await page
                .locator(".otl-alerts")
                .screenshot({ path: join(SHOTS, "alerts-sunday.png") });
        }

        // A tapped waiver alert: another league than the one shown, on the Waivers tab.
        await worker.evaluate(async () => {
            const [old] = await self.registration.getNotifications();
            old?.close();
            await self.registration.showNotification("Waivers before kickoff", {
                data: { url: "/app/league/#waivers/sleeper/999999999999/other" },
            });
            const [notification] = await self.registration.getNotifications();
            self.dispatchEvent(new NotificationEvent("notificationclick", { notification }));
        });
        const until = Date.now() + WAIT;
        const linked = () =>
            asked.some((a) => a.route === "/api/v1/sleeper/leagues/999999999999/waivers");
        while (!linked() && Date.now() < until)
            await new Promise((again) => setTimeout(again, 100));
        check(linked(), "a tapped waiver alert opens that league's Waivers tab");
        await page.getByRole("button", { name: "Lineup", exact: true }).click();

        // Found on for this league, the card is one closed line on a phone; a tap opens it.
        const line = page.locator("details.otl-alerts > summary");
        await line.waitFor();
        check(!(await page.locator(".otl-alerts[open]").count()), "alerts on are one closed line");
        await line.click();
        await page.getByRole("button", { name: "Turn off" }).click();
        await page.getByRole("button", { name: "Turn on alerts" }).waitFor();
        check(
            asked.some((a) => a.route === "/devices/remove"),
            "turning off removes this phone",
        );
        check(errors.length === 0, `no page or policy errors: ${errors.join("; ")}`);

        await read(browser, origin);
        check(
            asked.some((a) => a.route === "DELETE /messages"),
            "the messages can be deleted",
        );

        // The app open on the Board: a tap takes that same window to the league's Lineup.
        const home = await browser.newContext({ viewport: { width: 390, height: 844 } });
        await home.grantPermissions(["notifications"], { origin });
        home.setDefaultTimeout(WAIT);
        const app = await home.newPage();
        await app.addInitScript(prepare);
        await app.addInitScript(() => {
            Object.defineProperty(navigator, "standalone", { value: true });
        });
        await app.goto(`${origin}/app/board/`);
        await app.waitForFunction(() => navigator.serviceWorker.controller !== null);
        const [appWorker] = home.serviceWorkers();
        // The page listens (app-mode.js) once it has drawn.
        await app.waitForSelector('script[src$="app-mode.js"]', { state: "attached" });
        await app.waitForLoadState("networkidle");
        await appWorker.evaluate(async () => {
            await self.registration.showNotification("Lineup", {
                data: { url: "/app/league/#lineup" },
            });
            const [notification] = await self.registration.getNotifications();
            self.dispatchEvent(new NotificationEvent("notificationclick", { notification }));
        });
        await app.waitForURL(/\/app\/league\//);
        await app.getByRole("button", { name: "Lineup", pressed: true }).waitFor();
        check(home.pages().length === 1, "a tap takes the open app from the Board to the Lineup");

        // An iPhone's Safari, before the page is on the Home Screen.
        const phone = await browser.newContext({
            viewport: { width: 390, height: 844 },
            deviceScaleFactor: 2,
            userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)",
        });
        phone.setDefaultTimeout(WAIT);
        const safari = await phone.newPage();
        await safari.addInitScript(prepare);
        await safari.goto(`${origin}/app/league/#lineup`);
        await safari.getByText("An iPhone only sends alerts to apps on your Home Screen").click();
        await safari.getByText("Add to Home Screen").waitFor();
        check(true, "an iPhone is told to add the page to the Home Screen first");
        if (SHOTS) {
            await safari
                .locator(".otl-alerts")
                .screenshot({ path: join(SHOTS, "alerts-iphone.png") });
        }
    } finally {
        await browser.close();
        server.close();
    }
}

try {
    await main();
    clearTimeout(watchdog);
} catch (error) {
    console.error(error);
    process.exit(1);
}
