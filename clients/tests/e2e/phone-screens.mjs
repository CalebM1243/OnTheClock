// The screens the phone checks walk: every page of the site and of the League page, and the
// live draft's panel, with made-up answers. Used by crowding.e2e.mjs and large-text.e2e.mjs.
// Nothing reaches the internet: every request the pages make is answered here.
import { checkedPages } from "../../scripts/pages.mjs";
import { EARLY_PICKS } from "./early-fixture.mjs";
import * as made from "./league-fixture.mjs";
import { NEW_SCREENS } from "./new-screens.mjs";
import { HINDSIGHT_PATH } from "./newer-answers.mjs";
import { SHARED, answers } from "./screens.mjs";

export const PHONES = {
    "320 px": { viewport: { width: 320, height: 568 }, hasTouch: true, isMobile: true },
    "390 px": { viewport: { width: 390, height: 664 }, hasTouch: true, isMobile: true },
};
const PAGES = checkedPages("phone");
const TABS = ["This week", "Lineup", "Waivers", "Trades", "More"];
const MORE = [
    "NFL games",
    "Waiver results",
    "How teams were built",
    "What defenses give up",
    "Who is hurt",
    "Standings",
    "Week by week",
    "All rosters",
    "Weeks ahead",
    "Playoff odds",
    "Power rankings",
    "Luck",
    "Prizes",
    "League rules",
    "Rivalries",
    "League history",
    "Record book",
    "Awards",
    "Trades and pickups",
    "What if",
    "Lineup regret",
    "Season recap",
    "Managers",
    "Draft vs reality",
];
/** The live draft's panel, from the demo. */
const DRAFT = ["mine", "waiting", "auction", "nominate", "lost", "report"];

const ANSWERS = {
    "/lineup": made.lineupAdvice,
    "/lineup/matchup": made.bothLineups,
    "/waivers": made.waiverAdvice,
    "/power": made.powerRankings,
    "/strengths": made.strengths,
    "/weeks-ahead": made.weeksAhead,
    "/rivalries": made.rivalries,
    "/history": made.history,
    "/records": made.records,
    "/claims": made.claimsNight,
    "/built": made.built,
    "/awards": made.awardShelves,
    "/prizes": made.prizes,
    "/season-preview": made.seasonPreview,
    "/rules": made.leagueRules,
    "/playoff-odds": made.playoffOdds,
    "/trade-league": made.tradeLeague,
    "/trade-ideas": made.tradeIdeas,
    "/draft-report": made.draftReport,
    "/transactions": made.transactionsCard,
    "/activity": made.leagueActivity,
    "/nfl/games": made.nflGames,
    "/early-picks": () => EARLY_PICKS,
};

const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** A phone with a key and a league saved. */
export async function phone(browser, settings) {
    const context = await browser.newContext({ ...settings, reducedMotion: "reduce" });
    await context.addInitScript(() => {
        const { localStorage } = globalThis;
        localStorage.setItem(
            "ontheclock.dashboard.v1",
            JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
        );
        localStorage.setItem(
            "ontheclock.league.v1",
            JSON.stringify({ leagueId: "1180208371531350016", username: "someone" }),
        );
    });
    await context.route(/^https:\/\//, (route) => route.fulfill({ status: 404 }));
    await context.route("**/auth/me", (route) =>
        json(route, { google: false, signedIn: false, email: null }),
    );
    await context.route("**/api/v1/**", (route) => {
        const { pathname } = new URL(route.request().url());
        const end = Object.keys(ANSWERS).find((one) => pathname.endsWith(one));
        return end === undefined
            ? json(route, { detail: "Not in this test." }, 503)
            : json(route, ANSWERS[end]());
    });
    return context;
}

/** What opens the list of leagues: the league's name in a phone's header, else "Switch league". */
export const switchLeague = (page) =>
    page.locator('[aria-controls="otl-chooser"]').filter({ visible: true }).first();

/** Waits until the page's words have stood still for a moment. */
export async function settled(page) {
    let last = "";
    for (let i = 0; i < 60; i += 1) {
        await page.waitForTimeout(80);
        const now = await page.evaluate(() => document.body.innerText);
        if (now.trim() !== "" && now === last && !/…\s*$/.test(now)) return;
        last = now;
    }
}

export const openFolds = (page) =>
    page.evaluate(() => {
        for (const fold of document.querySelectorAll("details:not(.site-fold)")) fold.open = true;
    });

/** Puts other answers in place for one screen: by the end of the address, a status and a body. */
const answered = (answers) => (page) =>
    page.route("**/api/v1/**", (route) => {
        const { pathname } = new URL(route.request().url());
        const end = Object.keys(answers).find((one) => pathname.endsWith(one));
        return end === undefined ? route.fallback() : json(route, answers[end][1], answers[end][0]);
    });
const LEAGUE = "1180208371531350016";
const BEFORE = {
    [`/keepers/sleeper/${LEAGUE}`]: [
        200,
        {
            league: {
                teams: 12,
                scoring: "ppr",
                lineup: "1qb",
                flex: 1,
                bench: 6,
                kicker: true,
                tePremium: 0,
                passTd: 4,
                draftType: "snake",
                budget: 200,
                slot: 12,
                draftDate: Date.now() + 13 * 86_400_000,
                drafted: false,
            },
            players: [],
        },
    ],
    "/board": [200, made.usualPicks()],
    "/format": [
        200,
        {
            guillotine: false,
            name: "Office",
            status: "pre_draft",
            draftId: "9001",
            hasPlayers: false,
        },
    ],
};
const UNDRAFTED = answered(BEFORE);
/** The Draft page then, in a browser that can take alerts: its list ends with the reminder,
 * whose line under it was once printed over it (#3236; draft-between.e2e.mjs measures that). */
const REMINDS = async (page) => {
    await answered({
        ...BEFORE,
        "/api/v1/alerts": [200, { available: true, publicKey: "BA", draftReminders: false }],
    })(page);
    await page.addInitScript((id) => {
        const setup = {
            source: { kind: "sleeper", id },
            platform: "sleeper",
            teams: 12,
            scoring: "ppr",
            scoringChecked: true,
            settingsRead: true,
            formatRead: true,
            slot: 12,
        };
        globalThis.localStorage.setItem("ontheclock.setup.v1", JSON.stringify(setup));
    }, LEAGUE);
};
/** A playoff week: what it is for your team, and its game over ("Won by 15.6") or not on. */
export const playoffWeek = (round, state, score) => {
    const { live: _live, ...advice } = made.lineupAdvice();
    const live = {
        points: score?.[0],
        opponentPoints: score?.[1],
        left: 0,
        opponentLeft: 0,
        rough: false,
        unscored: false,
        ended: false,
        known: true,
        asOf: null,
    };
    const playoffs = { round, state, lastWeek: round === "final" };
    // Without a score there is no game: nobody to play, so no chance either.
    const game =
        score === undefined
            ? { opponent: null, opponentPoints: null, oddsSet: null, oddsBest: null }
            : { live, oddsIfTheyFix: null, holes: [], changes: [], upside: null, closeCalls: [] };
    const body = { ...advice, week: 17, playoffs, ...game };
    return answered({ "/lineup": [200, body] });
};
/** The lineup answer of a consolation game under way: nothing to change in the lineup, so the
 * first job is a pickup and the chance has no green part, which is when its move is said. */
export const consolationLineup = (odds) => ({
    ...made.lineupAdvice(),
    week: 16,
    playoffs: { round: "semifinals", state: "out", lastWeek: false },
    holes: [],
    changes: [],
    upside: null,
    closeCalls: [],
    autoSubs: [],
    oddsSet: odds,
    oddsBest: odds,
    oddsIfTheyFix: null,
    projectionsAt: new Date().toISOString(),
    live: { ...made.lineupAdvice(true).live, left: 7, opponentLeft: 7 },
});
/** The device saw another chance at 11:20 this morning, so the card says how far it has moved
 * (league/chance-seen.ts keeps the day's first look per league, person and team). */
export const sawThisMorning = (page, leagueId, chance) =>
    page.addInitScript(
        ({ id, seen }) => {
            // A night game after midnight belongs to the day before, as the page counts it.
            const day = new Date(Date.now() - 4 * 3_600_000);
            const at = new Date(day).setHours(11, 20, 0, 0);
            globalThis.localStorage.setItem(
                "ontheclock.league.chance.v1",
                JSON.stringify({ [id]: { ...seen, day: day.toDateString(), at } }),
            );
        },
        { id: `sleeper|${leagueId}|someone|1`, seen: { week: 16, chance, points: {}, theirs: 0 } },
    );
/** A consolation week whose chance came down from 28% to 16% since the morning (#1607): the
 * move, "7 of yours, 7 of theirs left" and "See both lineups" once stood on one line. */
const CONSOLATION = async (page) => {
    await answered({ "/lineup": [200, consolationLineup(0.16)] })(page);
    await sawThisMorning(page, LEAGUE, 0.28);
};
/** Two players over the league's limit, with a long name and every other way out. */
const who = (playerId, name, position, team) => ({ playerId, name, position, team });
const OVER = {
    count: 2,
    drop: [
        who("91", "Marquez Valdes-Scantling", "WR", "SEA"),
        who("92", "Josh Palmer", "WR", "BUF"),
    ],
    ir: [who("93", "Christian McCaffrey", "RB", "SF")],
    taxi: [who("94", "Jaxon Smith-Njigba", "WR", "SEA")],
    pickupsOnly: false,
};
const TOO_MANY = answered({
    "/lineup": [200, { ...made.lineupAdvice(), overRoster: OVER }],
    "/waivers": [200, { ...made.waiverAdvice(), overRoster: OVER }],
});
/** A game day with `yours` and `theirs` still to play, by name; `asOf` makes it an older ESPN
 * read, whose note once pushed the first job off the screen (#1716, #1718). */
const gameDay = (yours, theirs, asOf = null, known = true) => {
    const names = (all) => all.map((name) => ({ name, position: "WR" }));
    const live = {
        points: 61.4,
        opponentPoints: 58.4,
        left: yours.length,
        opponentLeft: theirs.length,
        leftNames: names(yours),
        opponentLeftNames: names(theirs),
        rough: true,
        unscored: asOf !== null,
        ended: false,
        known,
        asOf,
    };
    return answered({ "/lineup": [200, { ...made.lineupAdvice(), live }] });
};
const GAME_DAYS = [
    ["older ESPN scores", gameDay(["A", "B", "C", "D"], ["E"], "2026-12-20T01:20:00Z")],
    [
        "nothing scored at the read",
        gameDay(["A", "B", "C", "D"], ["E"], "2026-12-20T01:20:00Z", false),
    ],
    [
        "still to play",
        gameDay(
            ["Jameson Williams", "Amon-Ra St. Brown", "Kenneth Walker III"],
            ["Jahmyr Gibbs", "Jake Bates", "Christian McCaffrey"],
        ),
    ],
];
const NO_WEEK = answered({
    "/transactions": [409, { detail: "no week has been played yet" }],
    "/activity": [409, { detail: "no week has been played yet" }],
});

const address = (server) => `http://127.0.0.1:${server.address().port}`;

/** Presses the buttons of these names, one after the other. */
const press = (names) => async (page) => {
    for (const name of names) {
        await page.getByRole("button", { name, exact: true }).first().click();
        // Off what was clicked: a tile left under the pointer is measured with its hover
        // background, which is not how the screen is seen.
        await page.mouse.move(0, 0);
        await settled(page);
    }
};

/** Two of your own players side by side on the Lineup tab (#1605). */
async function compareTwo(page) {
    await press(["Lineup"])(page);
    const fold = page.locator("details.otl-any");
    await fold.locator("summary").click();
    const faces = fold.locator(".otl-any-faces button[aria-pressed]");
    await faces.nth(0).click();
    await faces.nth(1).click();
    await fold.locator("table").waitFor();
    await settled(page);
}

/** Pages that show only "couldn't load" without answers of their own (#2273). */
const FILLED = new Set(
    [
        "corrections",
        "grade",
        "handcuffs",
        "how-long-out",
        "near-the-goal",
        "nfl-playoffs",
        "offenses",
        "playoff-pool",
        "rankings",
        "leaders",
        "outlook",
        "roles",
        "rounds",
        "schedule",
        "scoring",
        "standings",
        "season",
        "streamers",
        "sunday",
        "teams",
    ].map((name) => `/${name}/`),
);

/** Every screen of the two servers: its name, its address, what to do `before` it opens (other
 * answers), and what to press to get to it.
 * `only` picks some by name. */
export const screensOf = (site, demo, only) =>
    [
        ...PAGES.map((path) => ({
            name: path,
            url: `${address(site)}${path}`,
            before: FILLED.has(path) ? answers : undefined,
        })),
        // It shows nothing until a draft is picked.
        {
            name: "a best possible draft",
            url: `${address(site)}${HINDSIGHT_PATH.slice("/app".length)}`,
            before: answers,
        },
        ...TABS.map((tab) => ({ name: tab, url: `${address(site)}/league/`, act: press([tab]) })),
        {
            name: "Both lineups",
            url: `${address(site)}/league/`,
            act: press(["Lineup", "See both lineups"]),
        },
        {
            name: "Just now",
            url: `${address(site)}/league/`,
            before: answered({
                "/lineup": [200, made.justNow().lineup],
                "/lineup/matchup": [200, made.justNow().both],
            }),
            act: press(["This week", "Show all"]),
        },
        {
            name: "Both lineups of another game",
            url: `${address(site)}/league/`,
            before: answered({
                "/lineup": [200, { ...made.lineupAdvice(), ...made.otherGames() }],
            }),
            act: press(["Lineup", "See both lineups", "Next game"]),
        },
        {
            name: "shared recap",
            url: `${address(site)}/recap/?id=demo`,
            before: answered({ "/recaps/demo": [200, SHARED] }),
        },
        { name: "Compare two", url: `${address(site)}/league/`, act: compareTwo },
        { name: "Two teams", url: `${address(site)}/league/#two-teams` },
        ...MORE.map((name) => ({
            name,
            url: `${address(site)}/league/`,
            act: press(["More", name]),
        })),
        ...["This week", "Lineup"].flatMap((tab) =>
            [
                ["title won", playoffWeek("final", "in", [128.4, 112.8])],
                ["bye", playoffWeek("quarterfinals", "bye")],
            ].map(([week, before]) => ({
                name: `${week}: ${tab}`,
                url: `${address(site)}/league/`,
                before,
                act: press([tab]),
            })),
        ),
        ...[["This week"], ["Lineup"], ["Lineup", "See both lineups"]].map((path) => ({
            name: `consolation week, chance moved: ${path.at(-1)}`,
            url: `${address(site)}/league/`,
            before: CONSOLATION,
            act: async (page) => {
                await press(path)(page);
                // The case is only worth its name while the card says the move.
                if (path.length === 1) await page.locator(".otl-moved").first().waitFor();
            },
        })),
        ...["This week", "Lineup", "Waivers"].map((tab) => ({
            name: `too many players: ${tab}`,
            url: `${address(site)}/league/`,
            before: TOO_MANY,
            act: press([tab]),
        })),
        ...["This week", "Lineup"].flatMap((tab) =>
            GAME_DAYS.map(([day, before]) => ({
                name: `${day}: ${tab}`,
                url: `${address(site)}/league/`,
                before,
                act: press([tab]),
            })),
        ),
        ...["Your league", "Waivers"].map((tab) => ({
            name: `before the draft: ${tab}`,
            url: `${address(site)}/league/`,
            before: UNDRAFTED,
            act: press([tab]),
        })),
        {
            name: "before the draft: Draft page",
            url: `${address(site)}/`,
            before: REMINDS,
            act: (page) => page.getByLabel("Remind me before my drafts").waitFor(),
        },
        {
            name: "before week 1: Managers",
            url: `${address(site)}/league/`,
            before: NO_WEEK,
            act: press(["More", "Managers"]),
        },
        ...NEW_SCREENS.map(({ name, path, before, act }) => ({
            name: `new: ${name}`,
            url: `${address(site)}${path}`,
            before,
            act: async (page) => {
                await act(page);
                await settled(page);
            },
        })),
        ...DRAFT.map((state) => ({
            name: `draft: ${state}`,
            url: `${address(demo)}/index.html?state=${state}&frozen=1`,
            panel: true,
        })),
    ].filter(({ name }) => only === undefined || name.includes(only));
