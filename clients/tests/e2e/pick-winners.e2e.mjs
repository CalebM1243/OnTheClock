// "Pick the winners" on Playoff odds (issue #2071) on a 320 px phone with a 14 team league:
// games chosen with the keyboard, the sentence a screen reader hears, nothing wider than the
// screen, and no request made by choosing.
//
//   npm run build:dashboard && node tests/e2e/pick-winners.e2e.mjs
//
// Made-up league; nothing reaches the internet. The whole run is stopped after a minute.
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { WAIT, check, serve } from "./audit.mjs";
import { launchBrowser } from "./browser.mjs";
import { json } from "./league-answers.mjs";
import { PHONES, phone, settled } from "./phone-screens.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
setTimeout(() => {
    console.error("e2e: still running after a minute, giving up");
    process.exit(2);
}, 60_000).unref();

const TEAMS = Array.from({ length: 14 }, (_, i) => i + 1);
const NAMES = Object.fromEntries(
    TEAMS.map((t) => [String(t), t === 3 ? "The Extraordinarily Long Team Name" : `Club ${t}`]),
);
const ahead = [11, 12, 13, 14].flatMap((week, later) =>
    Array.from({ length: 7 }, (_, i) => {
        const [team, opponent] = [i + 1, ((i + later) % 7) + 8];
        return [
            { week, team, opponent, chance: 0.6 },
            { week, team: opponent, opponent: team, chance: 0.4 },
        ];
    }).flat(),
);
const weeks = Array.from({ length: 10 }, (_, i) => i + 1);
const odds = {
    weeks,
    playoffTeams: 6,
    regularWeeks: 14,
    inSeason: true,
    medianGame: false,
    mine: 3,
    teamNames: NAMES,
    readAt: "2026-11-30T01:00:00Z",
    teams: TEAMS.map((team) => ({
        team,
        playoffs: weeks.map(() => 0.4),
        title: weeks.map(() => 0.07),
    })),
    swings: [],
    bracket: null,
    ahead,
};
const card = {
    moves: [],
    teams: [],
    weeksGraded: 10,
    season: 2026,
    teamNames: NAMES,
    luck: {
        weeks,
        teams: TEAMS.map((team) => ({
            team,
            wins: Math.max(0, 10 - team),
            losses: 10 - Math.max(0, 10 - team),
            ties: 0,
            pointsFor: 1500 - team,
            pointsAgainst: 1400,
            allPlayWins: 0,
            allPlayLosses: 0,
            allPlayTies: 0,
            expectedWins: 5,
            luck: 0,
            byWeek: weeks.map(() => 0),
        })),
    },
};

const site = await serve(join(root, "dist/dashboard"));
const browser = await launchBrowser();
try {
    const context = await phone(browser, PHONES["320 px"]);
    let asked = 0;
    await context.route("**/playoff-odds**", (route) => json(route, odds));
    await context.route("**/transactions**", (route) => {
        asked += 1;
        return json(route, card);
    });
    const page = await context.newPage();
    page.setDefaultTimeout(WAIT);
    await page.goto(`http://127.0.0.1:${site.address().port}/league/`);
    await settled(page);
    await page.waitForTimeout(2000);
    await page
        .getByRole("group", { name: "Section" })
        .getByRole("button", { name: "More", exact: true })
        .tap();
    await page.getByRole("button", { name: /^Playoff odds/ }).tap();
    const picks = page.locator(".otl-picks");
    await picks.waitFor();
    const said = () => picks.getByRole("status").textContent();
    const before = await said();
    const requests = asked;

    await picks.getByRole("button", { name: "Week 11" }).focus();
    for (let i = 0; i < 4; i++) await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    check(
        (await picks.locator('.otl-picks-games button[aria-pressed="true"]').count()) === 1,
        "a game is chosen with the keyboard",
    );
    await picks.getByRole("button", { name: "Fill in the likelier winners" }).tap();
    check((await said()).length > 0, `the sentence is said (${before} then ${await said()})`);
    check((await picks.locator(".otl-picks-table li").count()) === 14, "all 14 teams are listed");
    check((await picks.locator("[data-cut]").count()) === 1, "one line under the playoff places");
    const wide = await page.evaluate(() => {
        const out = [...globalThis.document.querySelectorAll(".otl-picks, .otl-picks *")].filter(
            (e) => e.getBoundingClientRect().right > globalThis.innerWidth + 0.5,
        );
        return out.map((e) => e.className).slice(0, 5);
    });
    check(wide.length === 0, `nothing in the card is wider than the phone ${wide.join(", ")}`);
    check(asked === requests, "choosing asked the server nothing");
    if (process.env.OTC_SHOTS) {
        await picks.screenshot({ path: join(process.env.OTC_SHOTS, "pick-winners-320.png") });
    }
    await picks.getByRole("button", { name: "Clear" }).tap();
    check((await said()) === before, "Clear puts it back");
    console.log("e2e: passed");
} finally {
    await browser.close();
    site.close();
}
