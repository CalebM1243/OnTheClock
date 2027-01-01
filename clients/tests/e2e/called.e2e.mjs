// The card "Did we call it?" in a finished draft's report (issue #3048), on a phone and a
// laptop, dark and light: when we named more of the picks, and when average pick order did.
//
//   npm run build:dashboard && node tests/e2e/called.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a picture of each. Nothing reaches the internet.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { PHONE, WAIT, pageProblems, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const recorded = JSON.parse(
    readFileSync(join(root, "tests/fixtures/channel-recorded.json"), "utf8"),
);
const TEAMS = 10;
const NARROW = { viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true };
const LAPTOP = { viewport: { width: 1440, height: 900 } };
const NAMES = ["Aces", "Bolts", "Comets", "Drifters", "Embers", "Foxes", "Giants Club", "Hawks"];

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const manager = (slot) => ({
    platformId: `m${slot}`,
    displayName: `Person ${slot}`,
    teamName: NAMES[slot - 1] ?? `Team name ${slot}`,
    draftSlot: slot,
    userId: null,
    hasAccount: null,
    division: null,
});

/** The recorded draft with ten teams, over. */
function over() {
    const message = JSON.parse(JSON.stringify(recorded.findLast((one) => one.type === "live")));
    const { snapshot } = message;
    const slots = Array.from({ length: TEAMS }, (_, i) => i + 1);
    const { context } = snapshot;
    context.managers = slots.map(manager);
    context.slotToManagerId = Object.fromEntries(slots.map((slot) => [slot, `m${slot}`]));
    Object.assign(context.settings, { teams: TEAMS, rounds: 16 });
    const [team] = snapshot.teams;
    snapshot.teams = slots.map((slot) => ({ ...team, managerId: `m${slot}` }));
    context.status = "complete";
    Object.assign(snapshot, { status: "complete", onTheClock: null, turns: [] });
    return { ...message, feed: "finished" };
}

const OURS = [8, 7, 6, 5, 5, 4, 4, 3, 3, 3, 2, 2, 3, 2, 2, 2];
const AVERAGE = [7, 6, 4, 5, 3, 3, 4, 2, 3, 2, 2, 1, 2, 2, 2, 1];
const sum = (list) => list.reduce((a, b) => a + b, 0);
const line = (pickNo, slot, name, position, chance) => ({ pickNo, slot, name, position, chance });

function card(ours, average) {
    return {
        kind: "league",
        since: 1,
        picks: 144,
        first: 31,
        three: sum(ours),
        averageFirst: 24,
        averageThree: sum(average),
        rounds: ours.map((one, i) => ({ of: i + 1, picks: 9, ours: one, average: average[i] })),
        teams: Array.from({ length: 9 }, (_, i) => ({
            of: i + 2,
            picks: 16,
            ours: 8 - (i === 4 ? 5 : i % 3),
            average: 5,
        })),
        best: [
            line(34, 7, "Jaylen Achane", "RB", 0.41),
            line(52, 9, "Marcus Nabers", "WR", 0.33),
            line(71, 3, "Theo Bowers", "TE", 0.29),
        ],
        missed: [
            line(12, 9, "Devon Hall", "RB", 0.004),
            line(45, 6, "Chris St. Brown-Montgomery", "WR", 0.012),
        ],
    };
}

async function tour(browser, base, device, settings, scheme, [what, ours, average, big]) {
    const context = await browser.newContext({
        ...settings,
        colorScheme: scheme,
        deviceScaleFactor: 2,
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    let asked = 0;
    try {
        await page.route("**/auth/me", (route) =>
            route.fulfill({ json: { google: false, signedIn: false, email: null } }),
        );
        await page.route("**/api/v1/**", (route) => route.fulfill({ json: [] }));
        await page.route("**/api/v1/called/**", (route) => {
            asked += 1;
            return route.fulfill({ json: { status: "ready", card: card(ours, average) } });
        });
        await page.routeWebSocket(/\/channel$/, (ws) => {
            ws.onMessage(() => {
                ws.send(JSON.stringify(over()));
                ws.send(JSON.stringify(recorded.find((one) => one.type === "report")));
            });
        });
        await page.addInitScript(() => {
            globalThis.localStorage.setItem(
                "ontheclock.dashboard.v1",
                JSON.stringify({ token: "k".repeat(24), draftId: null, slots: { 900001: 1 } }),
            );
        });
        await page.goto(`${base}/?draft=900001`);
        await page.getByRole("tab", { name: "Report" }).click();
        const box = page.getByRole("region", { name: "Did we call it?" });
        await box.waitFor();
        const said = await box.locator(".otr-called-big").textContent();
        if (said !== big) problems.push(`the big line says "${said}"`);
        await box.getByText("Best calls and biggest misses").click();
        await box.getByText("under 1%").waitFor();
        await box.scrollIntoViewIfNeeded();
        problems.push(...(await pageProblems(page, null, settings)));
        const cut = await box.evaluate((node) =>
            [...node.querySelectorAll("*")]
                .filter((part) => part.scrollWidth > part.clientWidth + 1 && part.clientWidth > 1)
                .filter((part) => globalThis.getComputedStyle(part).display !== "inline")
                .map((part) => part.textContent),
        );
        for (const words of cut) problems.push(`"${words}" is cut off`);
        if (asked !== 1) problems.push(`the card was asked for ${asked} times`);
        if (SHOTS !== null) {
            await box.screenshot({ path: join(SHOTS, `called-${what}-${device}-${scheme}.png`) });
            await page.screenshot({ path: join(SHOTS, `page-${what}-${device}-${scheme}.png`) });
        }
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    }
    await context.close();
    for (const problem of problems) console.error(`${what} ${device} ${scheme}: ${problem}`);
    if (problems.length === 0) console.log(`ok: ${what} ${device} ${scheme}`);
    return problems.length;
}

const WE = [
    "ours",
    OURS,
    AVERAGE,
    `We named ${sum(OURS)} of 144 picks in our first three guesses. ` +
        `Average pick order would have named ${sum(AVERAGE)}.`,
];
const THEY = [
    "average",
    AVERAGE,
    OURS,
    `Average pick order named ${sum(OURS)} of 144 picks in its first three guesses. ` +
        `We named ${sum(AVERAGE)}.`,
];

async function main() {
    const server = await serve(join(root, "dist/dashboard"));
    const base = `http://127.0.0.1:${server.address().port}`;
    const browser = await launchBrowser();
    let failed = 0;
    try {
        for (const scheme of ["dark", "light"]) {
            failed += await tour(browser, base, "phone", PHONE, scheme, WE);
            failed += await tour(browser, base, "laptop", LAPTOP, scheme, WE);
        }
        failed += await tour(browser, base, "phone", PHONE, "dark", THEY);
        failed += await tour(browser, base, "narrow", NARROW, "dark", WE);
    } finally {
        await browser.close();
        server.close();
        clearTimeout(watchdog);
    }
    if (failed > 0) process.exit(1);
}

await main();
