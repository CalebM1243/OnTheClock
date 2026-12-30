// "Fill in my players" on Keepers (#1407), in a real Chromium on a phone and a desktop, dark
// and light: one tap, or the link that asks for it, lists the person's players; a read that
// fails says so in the card; players typed by hand are replaced only after a yes.
//
//   npm run build:dashboard && node tests/e2e/keepers-fill.e2e.mjs
//
// OTC_SHOTS=<folder> also saves a screenshot of each step.
import { mkdirSync, mkdtempSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

import { DESKTOP, PHONE, SMALL_PHONE, WAIT, check, pageProblems, serve } from "./audit.mjs";
import { keeperLeague, keeperPlan } from "./league-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.OTC_SHOTS ?? null;
const LEAGUE = "1180208371531350016";
const NAME = "The Longest Running Porch League In The County";

const watchdog = setTimeout(() => {
    console.error("e2e: still running after three minutes, giving up");
    process.exit(2);
}, 180_000);

/** The site is served under /app/, as the server does. */
const site = mkdtempSync(join(tmpdir(), "otc-fill-"));
symlinkSync(join(root, "dist/dashboard"), join(site, "app"));
writeFileSync(join(site, "index.html"), "");

const json = (body, status = 200) => ({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
});
const READ = { ...keeperLeague(), leagueName: NAME };
READ.players = READ.players.map((p, i) => (i < 6 ? p : { ...p, round: null, drafted: false }));

/** Every player with a round, so the fill is worked out at once. */
const PRICED = {
    ...READ,
    players: READ.players.map((p, i) => ({ ...p, round: p.round ?? i + 3 })),
};

const kept = (playerId, name, over) => ({
    playerId,
    name,
    position: "WR",
    team: "KC",
    round: 9,
    price: null,
    named: false,
    likely: "likely",
    ...over,
});
const EVERYONE = {
    leagueName: NAME,
    draftType: "snake",
    maxKeepers: 3,
    final: false,
    costSeason: "2026",
    roundsEarlier: 0,
    teams: [
        { name: "Mine", mine: true, noCost: 0, keepers: [] },
        {
            name: "The Very Long Named Porch Sitters Of The County",
            mine: false,
            noCost: 2,
            keepers: [
                kept("11", "Alexandrina Worthington-Smythe", { named: true, likely: null }),
                kept("12", "Bo Catcher"),
                kept("13", "Cy Runner", { likely: "maybe", round: 12 }),
            ],
        },
        { name: "Nobody Here", mine: false, noCost: 0, keepers: [] },
    ],
    back: [{ playerId: "21", name: "Dee Passer", position: "QB", team: "KC", pick: 4 }],
};
const fill = (page) => page.getByRole("button", { name: "Fill in my players" });
const list = (page) => page.locator(".otk-list > li");

async function addByHand(page) {
    await page.getByLabel("Add a player (type a name)").fill("Han");
    await page.getByRole("button", { name: /Hand Typed/ }).click();
    await list(page).first().waitFor();
}

/** name, how the page is opened, what the server answers, and what is done and expected. */
const STEPS = [
    {
        name: "ready",
        async act(page, asked) {
            await fill(page).waitFor();
            if (asked.length > 0) throw new Error("Sleeper was read before a tap");
        },
    },
    {
        name: "filled",
        async act(page) {
            await fill(page).click();
            await page.getByText(/^Costs are the 2026 draft's/).waitFor();
            if ((await list(page).count()) !== 8) throw new Error("not all 8 players are listed");
        },
    },
    {
        // #3198: the answer is on the first screen, with no scroll and no second tap.
        name: "answered",
        answer: json(PRICED),
        async act(page) {
            await fill(page).click();
            await page.locator(".otk-verdict").waitFor();
            const below = await page
                .locator(".otk-verdict")
                .evaluate((el) => el.getBoundingClientRect().bottom - globalThis.innerHeight);
            if (below > 0) throw new Error(`the answer ends ${below}px below the first screen`);
        },
    },
    {
        name: "link",
        path: "keepers/#fill",
        async act(page, asked) {
            await page.getByText(/^Costs are the 2026 draft's/).waitFor();
            if (asked.length !== 1) throw new Error(`the league was read ${asked.length} times`);
        },
    },
    {
        name: "failed",
        answer: json({ detail: "you have no team in this league" }, 404),
        async act(page) {
            await fill(page).click();
            await page.getByText("You have no team in this league.").waitFor();
            await addByHand(page);
            await page.getByRole("button", { name: "Remove Hand Typed" }).click();
            await page.getByText("You have no team in this league.").waitFor();
        },
    },
    {
        name: "ask",
        async act(page) {
            await addByHand(page);
            await page.getByText("Read my keepers from Sleeper").click();
            await page.getByRole("button", { name: "Read my league" }).click();
            await page.getByText(/^Your list already has a player/).waitFor();
            if ((await list(page).count()) !== 1) throw new Error("the list changed unasked");
        },
    },
    {
        name: "others",
        async act(page) {
            await page.getByRole("button", { name: "Show the other teams" }).click();
            await page.getByRole("heading", { name: "Back in the draft" }).waitFor();
            await page.getByText("Likely · round 9").waitFor();
        },
    },
    {
        name: "espn",
        path: "keepers/#fill",
        source: { kind: "espn", id: "11111111" },
        async act(page, asked) {
            await page.getByLabel("Add a player (type a name)").waitFor();
            await page.waitForTimeout(300);
            if (asked.length > 0 || (await fill(page).count()) > 0)
                throw new Error("an ESPN league offers a Sleeper read");
        },
    },
];

async function run(browser, base, step, device, settings, scheme) {
    const context = await browser.newContext({ ...settings, colorScheme: scheme });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    const problems = [];
    const asked = [];
    page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
    try {
        await page.route(/sleepercdn|espncdn/, (route) => route.abort());
        await page.route("**/api/v1/**", (route) => route.fulfill(json({})));
        await page.route("**/api/v1/keepers", (route) => route.fulfill(json(keeperPlan())));
        await page.route("**/api/v1/keepers/players?**", (route) =>
            route.fulfill(
                json([{ playerId: "99", name: "Hand Typed", position: "RB", team: "KC" }]),
            ),
        );
        await page.route("**/api/v1/keepers/sleeper/*/everyone?**", (route) =>
            route.fulfill(json(EVERYONE)),
        );
        await page.route("**/api/v1/keepers/sleeper/*?**", (route) => {
            asked.push(route.request().url());
            return route.fulfill(step.answer ?? json(READ));
        });
        await page.addInitScript(
            ([setup, choice]) => {
                const keep = (key, value) =>
                    globalThis.localStorage.setItem(key, JSON.stringify(value));
                keep("ontheclock.dashboard.v1", {
                    token: "k".repeat(24),
                    draftId: null,
                    slots: {},
                });
                keep("ontheclock.setup.v1", setup);
                keep("ontheclock.league.v1", choice);
            },
            [
                { source: step.source ?? { kind: "sleeper", id: LEAGUE, name: NAME } },
                { leagueId: LEAGUE, username: "someone", name: NAME },
            ],
        );
        await page.goto(`${base}/app/${step.path ?? "keepers/"}`);
        await step.act(page, asked);
        await page.waitForTimeout(200);
        problems.push(...(await pageProblems(page, null, settings)));
        if (SHOTS !== null)
            await page.screenshot({
                path: join(SHOTS, `${step.name}-${device}-${scheme}.png`),
                fullPage: true,
            });
    } catch (error) {
        problems.push(error.message.split("\n")[0]);
    } finally {
        await context.close();
    }
    return problems.map((line) => `${step.name} ${device} ${scheme}: ${line}`);
}

async function main() {
    if (SHOTS !== null) mkdirSync(SHOTS, { recursive: true });
    const server = await serve(site);
    const base = `http://127.0.0.1:${server.address().port}`;
    const executablePath = process.env.OTC_CHROMIUM;
    const browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}) });
    try {
        const problems = [];
        for (const step of STEPS)
            for (const [device, settings] of [
                ["desktop", DESKTOP],
                ["phone", PHONE],
                ["360px", SMALL_PHONE],
            ])
                for (const scheme of ["dark", "light"])
                    problems.push(...(await run(browser, base, step, device, settings, scheme)));
        check(
            problems.length === 0,
            `Keepers fills in your players${problems.length ? `:\n  ${problems.join("\n  ")}` : ""}`,
        );
    } finally {
        await browser.close();
        server.close();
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
