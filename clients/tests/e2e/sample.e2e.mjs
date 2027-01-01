// The sample league (/app/sample/, issue #2533) in a real Chromium: each tab opens on a phone
// and on a laptop with nothing asked of the server and no error words, the browser's saved
// league is left alone, and This week and Lineup pass axe in both looks.
//
//   npm run build:dashboard && node tests/e2e/sample.e2e.mjs
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { CALM, axeProblems } from "./audit.mjs";
import { standInServer } from "./server.mjs";

const staticDir = fileURLToPath(new URL("../../dist/dashboard", import.meta.url));
const WAIT = 15_000;
// What the person had saved before they looked at the sample.
const SAVED = {
    "ontheclock.league.v1": JSON.stringify({ leagueId: "900000000000000001", username: "me" }),
    "ontheclock.league.platform.v1": "sleeper",
};
// Each tab by its address, with words that are there once its answers are drawn.
const TABS = [
    ["week", "Do now"],
    ["lineup", "Changes to make"],
    ["waivers", "Claim "],
    ["trade", "You give"],
    ["standings", "Your place"],
    ["power", "Power rankings after week 9"],
    ["odds", "Playoff chances"],
    ["week-recap", "The other games"],
    ["league-history", "Champions"],
    ["lineup/both", "Sunday Scaries"],
    ["players", "Free only"],
    ["all-rosters", "Every team's players"],
    ["week-by-week", "The race after week 9"],
    ["prizes", "Won so far"],
    ["your-sunday", "Your starters and your opponent's"],
];
const BAD =
    /Not in the sample|couldn.t|didn.t load|wasn.t found|Try again|Sign in|sign-in has ended/i;

const server = standInServer([], { staticDir }).server;
await new Promise((ready) => server.listen(0, "127.0.0.1", ready));
const base = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({
    executablePath: process.env.OTC_CHROMIUM || undefined,
});
const stop = setTimeout(() => process.exit(1), 8 * 60 * 1000);
stop.unref();

async function open(viewport, colorScheme) {
    const context = await browser.newContext({
        viewport,
        colorScheme,
        ...CALM,
        serviceWorkers: "block",
        // axe is added to the page as a script of its own.
        bypassCSP: true,
    });
    await context.addInitScript((saved) => {
        for (const [key, value] of Object.entries(saved))
            globalThis.localStorage.setItem(key, value);
    }, SAVED);
    const page = await context.newPage();
    const seen = { asked: [], errors: [] };
    await page.route(/sleepercdn|espncdn/, (route) => route.abort());
    page.on("request", (r) => r.url().includes("/api/v1/") && seen.asked.push(r.url()));
    page.on("pageerror", (e) => seen.errors.push(e.message));
    return { context, page, seen };
}

// Every button and link, one of each kind: nothing may fail, ask for what the sample has no
// answer for, or lead off the sample page except by the header's own links.
const TAPPABLE = "#app button, #app a, #app summary, #app [role=button]";
const FAILED = /Not in the sample|couldn.t|didn.t load|wasn.t found|Try again|isn.t here/i;
const LEAVES = new Set(["/app/league/"]);

/** Links shown that lead off the sample's page; the site's own header and footer don't count. */
const linksOut = (page) =>
    page.locator("#app a[href]").evaluateAll(
        (all, allowed) =>
            all
                .filter((a) => a.closest(".ot-sitenav, .ot-bar, footer") === null)
                .filter((a) => a.getClientRects().length > 0)
                .map((a) => new URL(a.href).pathname + new URL(a.href).search)
                .filter((to) => !to.startsWith("/sample/") && !allowed.includes(to)),
        [...LEAVES],
    );

async function tapEverything(page, seen, name) {
    const tried = new Set();
    const away = [];
    for (const [tab, words] of TABS) {
        await show(page, tab, words);
        away.push(...(await linksOut(page)).map((to) => `${name} ${tab}: ${to}`));
        const kinds = await page
            .locator(TAPPABLE)
            .evaluateAll((all) =>
                all.map((e) => `${e.tagName}|${e.className}|${e.getAttribute("href") ?? ""}`),
            );
        for (const [at, kind] of kinds.entries()) {
            if (tried.has(kind)) continue;
            const target = page.locator(TAPPABLE).nth(at);
            if (!(await target.isVisible())) continue;
            tried.add(kind);
            // The site's own header and footer go where they say: they aren't the sample's.
            if (await target.evaluate((e) => e.closest(".ot-sitenav, .ot-bar, footer") !== null))
                continue;
            if ((await target.getAttribute("href")) !== null) continue;
            const label = `${name} ${tab}: ${kind}`;
            await target.click({ timeout: 2000 }).catch(() => {});
            await page.waitForTimeout(350);
            const missed = await page.evaluate(() => globalThis.sampleMissed ?? []);
            assert.deepEqual(missed, [], label);
            away.push(...(await linksOut(page)).map((to) => `${name} ${tab}: ${to}`));
            const text = await page.locator("body").innerText();
            assert.ok(!FAILED.test(text), `${label}: ${FAILED.exec(text)?.[0]}`);
            assert.ok(new URL(page.url()).pathname.startsWith("/sample/"), label);
            await show(page, tab, words);
        }
    }
    assert.deepEqual([...new Set(away)], [], "links out of the sample");
    assert.deepEqual(seen.errors, [], `${name} taps`);
    return tried.size;
}

let visits = 0;
/** A name on each tab opens that player, and back closes him, still on the same tab. */
async function openNames(page, name) {
    const opened = [];
    for (const [tab, words] of TABS) {
        await show(page, tab, words);
        const tap = page
            .locator('#app .ot-tapname:visible, #app [aria-label$=", player details"]:visible')
            .first();
        if ((await tap.count()) === 0) continue;
        const label = (await tap.getAttribute("aria-label")) ?? (await tap.innerText());
        const who = label.replace(/, player details$/, "");
        await tap.click();
        const view = page.locator("dialog.otv");
        await view
            .getByText(/Points|a game/)
            .first()
            .waitFor({ timeout: WAIT });
        assert.equal(await view.locator("#otv-name").innerText(), who);
        opened.push(tab);
        const text = await view.innerText();
        assert.ok(!FAILED.test(text), `${name} ${tab} ${who}: ${FAILED.exec(text)?.[0]}`);
        assert.deepEqual(await linksOut(page), [], `${name} ${tab}`);
        await page.goBack();
        await view.waitFor({ state: "detached", timeout: WAIT });
        // Still on the same tab: its words are there.
        await page.getByText(words).first().waitFor({ timeout: WAIT });
    }
    assert.deepEqual(await page.evaluate(() => globalThis.sampleMissed ?? []), [], name);
    return opened;
}

async function show(page, tab, words) {
    // A new address each time, so what a tap opened is gone.
    visits += 1;
    // So is what the tab keeps: a half-made trade comes back on the view it was left on.
    await page.evaluate(() => globalThis.sessionStorage.clear()).catch(() => {});
    await page.goto(`${base}/sample/index.html?at=${visits}#${tab}`);
    await page.getByText(words).first().waitFor({ timeout: WAIT });
}

/** The whole sample on one screen size: every tab, game, name and kind of tap. */
async function walk(name, viewport) {
    const { context, page, seen } = await open(viewport, "dark");
    for (const [tab, words] of TABS) {
        await show(page, tab, words);
        const text = await page.locator("#app").innerText();
        assert.ok(!BAD.test(text), `${name} ${tab}: ${BAD.exec(text)?.[0]}`);
        assert.ok(text.includes("This is a sample league"), `${name} ${tab}: no bar`);
        const wide = await page.evaluate(
            () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        );
        assert.ok(wide <= 0, `${name} ${tab}: ${wide} px wider than the screen`);
    }
    await show(page, "week", "Do now");
    await page.getByRole("button", { name: "More", exact: true }).click();
    const more = page.locator(".otl-menu");
    await more.waitFor({ timeout: WAIT });
    assert.equal(await more.getByText("Rivalries").count(), 0, "a page the sample lacks");
    const kept = await page.evaluate(() => ({ ...globalThis.localStorage }));
    for (const [key, value] of Object.entries(SAVED))
        assert.equal(kept[key], value, `${name}: ${key} changed`);
    assert.deepEqual(
        Object.keys(kept)
            .filter((key) => key.startsWith("ontheclock.league"))
            .sort(),
        Object.keys(SAVED).sort(),
    );
    assert.deepEqual(seen, { asked: [], errors: [] }, name);
    // Every game of the week, one after the other, each with its own two teams.
    await show(page, "lineup", "Changes to make");
    await page.getByRole("button", { name: "See both lineups" }).click();
    await page.getByText("1 of 6").waitFor({ timeout: WAIT });
    for (let game = 2; game <= 6; game += 1) {
        await page.getByRole("button", { name: "Next game" }).click();
        await page.getByText(`${game} of 6`).waitFor({ timeout: WAIT });
        await page.waitForTimeout(350);
        const text = await page.locator("#app").innerText();
        assert.ok(!FAILED.test(text), `${name} game ${game}: ${FAILED.exec(text)?.[0]}`);
        assert.ok(!/ago|read on ESPN/.test(text), `${name} game ${game}: an old read`);
    }
    // A visitor who stays: the League page counts a person's leagues a few seconds after it
    // opens, and the sample has no list of them to ask for.
    await page.waitForTimeout(6000);
    assert.deepEqual(await page.evaluate(() => globalThis.sampleMissed ?? []), [], name);
    // Your Sunday is a page of its own: in from the bar, and back to the league. The bar's
    // own link: "See also" at the foot has one of the same name, to the real page.
    await show(page, "week", "Do now");
    await page.getByRole("note").getByRole("link", { name: "Your Sunday" }).click();
    await page.getByText("Your starters and your opponent's").waitFor({ timeout: WAIT });
    assert.equal(await page.locator('#app a[href^="/app/teams/#"]').count(), 0, name);
    await page.getByRole("link", { name: "Back to the league" }).click();
    await page.getByText("Do now").first().waitFor({ timeout: WAIT });
    const opened = await openNames(page, name);
    console.log(`${name}: a player opened on ${opened.join(", ")}`);
    const kinds = await tapEverything(page, seen, name);
    console.log(`${name}: ${TABS.length} tabs, ${kinds} kinds of tap`);
    await context.close();
}

/** This week and Lineup pass axe in both looks. */
async function rules() {
    for (const look of ["light", "dark"]) {
        const { context, page } = await open({ width: 390, height: 844 }, look);
        for (const [tab, words] of TABS.slice(0, 2)) {
            await show(page, tab, words);
            assert.deepEqual(await axeProblems(page), [], `${look} ${tab}`);
        }
        await context.close();
    }
}

try {
    // Two taps from the front page to the sample week.
    {
        // A visitor who has nothing saved.
        const context = await browser.newContext({
            viewport: { width: 390, height: 844 },
            serviceWorkers: "block",
        });
        const page = await context.newPage();
        await page.goto(`${base}/index.html`);
        await page.getByRole("button", { name: "See a sample league" }).click();
        await page.getByRole("link", { name: "Walk through this league" }).click();
        // The stand-in server has no folder pages; the address is what is checked.
        await page.waitForURL(/\/sample\/$/, { timeout: WAIT });
        await context.close();
    }
    // Side by side: each has a browser context of its own, and most of a walk is waiting.
    await Promise.all([
        walk("phone", { width: 390, height: 844 }),
        walk("laptop", { width: 1366, height: 768 }),
        rules(),
    ]);
    console.log("sample league: passed");
} finally {
    await browser.close();
    server.close();
}
