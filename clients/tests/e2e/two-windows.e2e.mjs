// The site open in two windows, in Chromium: a league chosen in one never puts its moves
// under the other league's name in the other, and signing out in one signs out the other.
//
//   npm run build:dashboard && node tests/e2e/two-windows.e2e.mjs
//
// Nothing here reaches the internet: every request is answered here.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, WAIT, check, serve } from "./audit.mjs";
import { lineupAdvice, waiverAdvice } from "./league-fixture.mjs";

const ONE = "1180208371531350016";
const TWO = "1180208371531350027";
const NAMES = { [ONE]: "One League", [TWO]: "Two League" };
const ACCOUNT = {
    name: "jake",
    signIn: "google",
    email: "jake@example.com",
    createdAt: "2026-12-01T10:00:00Z",
    lastSeenAt: "2026-12-14T22:00:00Z",
    sessions: [],
    kept: [],
};
let signedIn = true;
const asked = [];

function answer(route, window) {
    const { pathname } = new URL(route.request().url());
    const json = (body, status = 200) => route.fulfill({ status, json: body });
    asked.push(`${window} ${pathname}`);
    if (pathname === "/auth/me")
        return json({ google: true, signedIn, email: signedIn ? ACCOUNT.email : null });
    if (pathname === "/auth/signout") {
        signedIn = false;
        return json({});
    }
    if (!signedIn) return json({ detail: "Sign in." }, 401);
    if (pathname === "/api/v1/account") return json(ACCOUNT);
    if (/\/users\/[^/]+\/leagues$/.test(pathname))
        return json(
            Object.entries(NAMES).map(([leagueId, name]) => ({
                leagueId,
                name,
                teams: 12,
                guillotine: false,
                draftId: null,
                draftStart: null,
                status: "in_season",
            })),
        );
    if (pathname.endsWith("/lineup")) return json(lineupAdvice());
    if (pathname.endsWith("/waivers")) return json(waiverAdvice());
    if (pathname.endsWith("/format")) return json({ status: "in_season", draftId: null });
    return json({ detail: "Not in this test." }, 404);
}

const browser = await chromium.launch({ executablePath: process.env.OTC_CHROMIUM });
const server = await serve(
    join(fileURLToPath(new URL("../..", import.meta.url)), "dist/dashboard"),
);
const base = `http://127.0.0.1:${server.address().port}`;
const context = await browser.newContext({ ...DESKTOP, serviceWorkers: "block" });
context.setDefaultTimeout(WAIT);
await context.addInitScript((league) => {
    const store = globalThis.localStorage;
    if (store.getItem("seeded") !== null) return;
    store.setItem("seeded", "1");
    store.setItem(
        "ontheclock.dashboard.v1",
        JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
    );
    store.setItem(
        "ontheclock.league.v1",
        JSON.stringify({ leagueId: league, username: "someone", name: "One League" }),
    );
    store.setItem("ontheclock.league.count.v1", JSON.stringify({ n: 1, at: Date.now() }));
}, ONE);

async function open(window, path) {
    const page = await context.newPage();
    await page.route(/\/(api|auth)\//, (route) => answer(route, window));
    await page.goto(`${base}${path}`);
    return page;
}
const bar = (page) => page.locator(".otl-bar");

try {
    const first = await open("first", "/league/#lineup");
    await bar(first).getByText("One League").first().waitFor();
    const second = await open("second", "/league/");
    await second.getByRole("button", { name: "Switch league" }).click();
    await second
        .getByRole("button", { name: /Two League/ })
        .first()
        .click();
    await bar(second).getByText("Two League").first().waitFor();

    // The tab may have its moves already (Lineup reads them too), so earlier reads count.
    await first.bringToFront();
    await first.getByText("Waivers", { exact: true }).first().click();
    await first.getByRole("heading", { name: /waiver moves/ }).waitFor();
    check(
        (await bar(first).getByText("One League").count()) > 0,
        "the first window still says One League",
    );
    const read = asked.filter((line) => line.startsWith("first") && line.endsWith("/waivers"));
    check(
        read.length > 0 && read.every((line) => line.includes(ONE)),
        `and shows that league's moves (${read.join(", ")})`,
    );
    const account = await open("account", "/account/");
    await account.getByRole("button", { name: "Sign out", exact: true }).click();
    await account.getByText("You're signed out.").waitFor();
    for (const page of [first, second])
        await page.getByRole("heading", { name: "Sign in to see your league" }).waitFor();
    check(true, "signing out in one window signs out the others");
    const left = await first.evaluate(() =>
        globalThis.localStorage.getItem("ontheclock.league.v1"),
    );
    check(left === null, "and no league is left in the browser");
    console.log("e2e: passed");
} finally {
    await browser.close();
    server.close();
}
