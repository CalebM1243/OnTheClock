// This week on a laptop (#2952), at 1280 and 1440 px, in four moments (before any game on a
// Tuesday, Sunday before the games, during, after):
//  - each starter is a row whose name, game and number can be read without a tap;
//  - the two columns end within 200 px of each other;
//  - a phone keeps its row of faces, and asks for none of the new cards' reads.
//
//   npm run build:dashboard && node tests/e2e/laptop-side.e2e.mjs
//
// Nothing reaches the internet. Every wait has a limit, and the run is stopped after two
// minutes. Set SHOTS to a folder to keep a picture of each screen.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import {
    lineupAdvice,
    playoffOdds,
    tradeLeague,
    transactionsCard,
    waiverAdvice,
} from "./league-fixture.mjs";
import { phone, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const SHOTS = process.env.SHOTS;

const watchdog = setTimeout(() => {
    console.error("e2e: still running after two minutes, giving up");
    process.exit(2);
}, 120_000);

const HOUR = 3_600_000;
const at = (hours) => new Date(Date.now() + hours * HOUR).toISOString();

/** The week at one of its moments. `over`: how many starters are done; `on`: playing. */
function moment(over, on, kickoffIn) {
    const advice = { ...lineupAdvice(false, false, true), startersKnown: true };
    let seat = 0;
    advice.best = advice.best.map((one) => {
        if (one.player === null) return one;
        const i = seat++;
        const scored = i < over + on ? 4 + i * 1.7 : undefined;
        const rest =
            scored === undefined
                ? { locked: false, kickoff: at(kickoffIn) }
                : i < over
                  ? { locked: true, scored, projected: scored, low: scored, high: scored }
                  : { locked: true, scored, low: scored, high: scored + 12 };
        const player = { ...one.player, scored: undefined, ...rest };
        return { ...one, player };
    });
    delete advice.setSeats;
    return advice;
}

const MOMENTS = {
    Tuesday: () => moment(0, 0, 120),
    "Sunday before": () => moment(0, 0, 2),
    "Sunday during": () => moment(3, 4, 2),
    "Sunday after": () => moment(20, 0, -30),
};

/** The league's rosters, with numbers for ids as ESPN's are. */
function rosters() {
    const league = tradeLeague();
    for (const team of league.teams)
        team.players.forEach((p, k) => {
            p.playerId = String(Number(team.teamId) * 100 + k);
        });
    return league;
}

const newsRows = (rosters) =>
    rosters.slice(0, 4).map((p, i) => ({
        playerId: p.playerId,
        espnId: Number(p.playerId),
        name: p.name,
        position: p.position,
        team: "KC",
        day: `2026-12-2${8 - i}`,
        known: true,
        facts: [{ kind: "injury", before: null, after: "Questionable" }],
    }));

const json = (route, body) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

/** The league's answers for the cards: your team is number 3 in each. */
async function cards(page, lineup, asked) {
    const league = rosters();
    const mine = league.teams.find((t) => t.mine);
    const odds = playoffOdds();
    const last = odds.weeks.at(-1);
    const answers = {
        "/lineup": { ...lineup, week: last + 1 },
        "/waivers": waiverAdvice(),
        "/trade-league": league,
        "/playoff-odds": {
            ...odds,
            mine: 3,
            regularWeeks: last + 3,
            ahead: [{ week: last + 2, team: 3, opponent: 5, chance: 0.54 }],
        },
        "/transactions": { ...transactionsCard(), mine: 3 },
        "/today": { today: "2026-12-29", days: 7, rows: newsRows(mine.players), missing: [] },
    };
    await page.route("**/api/v1/**", (route) => {
        const { pathname } = new URL(route.request().url());
        const end = Object.keys(answers).find((one) => pathname.endsWith(one));
        if (end !== undefined) asked?.push(end);
        return end === undefined ? route.fallback() : json(route, answers[end]);
    });
}

const browser = await launchBrowser();
const site = await serve(join(root, "dist/dashboard"));
const url = `http://127.0.0.1:${site.address().port}/league/`;

/** The same league read as an ESPN one. */
const asEspn = (page) =>
    page.addInitScript(() => {
        globalThis.localStorage.setItem("ontheclock.league.platform.v1", "espn");
        globalThis.localStorage.setItem("ontheclock.league.espn.v1", "123456");
    });

async function open(context, lineup, asked, platform = "Sleeper") {
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    if (platform === "ESPN") await asEspn(page);
    await cards(page, lineup, asked);
    await page.goto(url);
    await settled(page);
    return page;
}

try {
    for (const width of [1280, 1440]) {
        const context = await phone(browser, { viewport: { width, height: 900 } });
        for (const platform of ["Sleeper", "ESPN"]) {
            for (const [name, lineup] of Object.entries(MOMENTS)) {
                const where = `${width} px, ${platform}, ${name}`;
                const page = await open(context, lineup(), undefined, platform);
                await page.locator(".otl-named li").first().waitFor();
                await page.locator("#otl-side-news, #otl-side-place").first().waitFor();
                await settled(page);
                const seen = await page.evaluate(() => {
                    const bottom = (selector) =>
                        document.querySelector(selector).getBoundingClientRect().bottom;
                    return {
                        main: bottom(".otl-weekmain"),
                        side: bottom(".otl-weekside"),
                        cards: [...document.querySelectorAll(".otl-later h2")]
                            .filter((h) => h.getBoundingClientRect().height > 0)
                            .map((h) => h.textContent),
                        rows: [...document.querySelectorAll(".otl-named li")].map((row) => ({
                            height: Math.round(row.getBoundingClientRect().height),
                            name: row.querySelector("strong")?.textContent ?? "",
                            game: row.querySelector(".otl-face-when")?.textContent ?? "",
                            points: row.querySelector(".otl-face-pts")?.textContent ?? "",
                        })),
                    };
                });
                const apart = Math.round(Math.abs(seen.main - seen.side));
                console.log(`${where}: ${apart} px apart, cards: ${seen.cards.join(", ")}`);
                check(apart <= 200, `${where}: the columns end within 200 px (${apart})`);
                check(
                    seen.rows.length >= 8 &&
                        seen.rows.every((r) => r.name !== "" && r.game !== "" && r.points !== ""),
                    `${where}: every starter has a name, a game and a number`,
                );
                check(
                    seen.rows.every((r) => r.height <= 46),
                    `${where}: a row is about 40 px (${seen.rows.map((r) => r.height)})`,
                );
                if (SHOTS)
                    await page.screenshot({ path: `${SHOTS}/${width}-${platform}-${name}.png` });
                await page.close();
            }
        }
        await context.close();
    }
    const small = await phone(browser, { viewport: { width: 390, height: 844 } });
    const asked = [];
    const page = await open(small, MOMENTS["Sunday during"](), asked);
    await page.locator(".otl-faces li").first().waitFor();
    check(
        (await page.locator(".otl-named, .otl-later").count()) === 0,
        "390 px: faces, and no new cards",
    );
    check(!asked.includes("/playoff-odds"), "390 px: the cards' reads are not asked for");
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/390.png`, fullPage: true });
    await small.close();
    console.log("e2e: passed");
} finally {
    clearTimeout(watchdog);
    await browser.close();
    site.close();
}
