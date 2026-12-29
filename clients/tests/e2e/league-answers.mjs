// What the league pages are shown in a browser test: a made-up 12-team Sleeper league whose
// every API call is answered from league-fixture.mjs. Used by league-pages.e2e.mjs and by the
// front page's pictures (scripts/front-images.mjs), so the pictures are drawn by the real pages.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import {
    bothLineups,
    draftReport,
    followedPlayers,
    freePlayers,
    keeperLeague,
    keeperPlan,
    guillotineLeague,
    leagueActivity,
    lineupAdvice,
    playoffOdds,
    powerRankings,
    strengths,
    weeksAhead,
    rivalries,
    rivalGames,
    history,
    injuryLuck,
    records,
    claimsNight,
    pastDrafts,
    built,
    awardShelves,
    prizes,
    seasonPreview,
    leagueRules,
    practicePlayers,
    practiceState,
    tradeAnalysis,
    tradeIdeas,
    tradeLeague,
    transactionsCard,
    waiverAdvice,
    weekStory,
    weekPreview,
    nflGames,
    allowedByDefense,
    whoIsHurt,
    nflBox,
} from "./league-fixture.mjs";
import { SILHOUETTE } from "./trades-fixture.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const showcase = (name) =>
    JSON.parse(readFileSync(join(root, "../backend/src/ontheclock/showcase", name), "utf8"));
export const LEAGUE = "1180208371531350016";

export const json = (route, body, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

/** A user's leagues; the extremes are a 100-character name without a space and an emoji one. */
export const userLeagues = (extremes) => [
    {
        leagueId: LEAGUE,
        name: extremes ? "W".repeat(100) : "Office League",
        teams: 12,
        guillotine: false,
    },
    {
        leagueId: "1180208371531350017",
        name: extremes ? "🏈🔥 Chopped 🏆" : "Chopped",
        teams: 18,
        guillotine: true,
    },
];

function leagueNews(extremes) {
    const long = extremes ? "W".repeat(40) : null;
    const row = (playerId, name, over) => ({
        playerId,
        name: long ?? name,
        position: "RB",
        club: "NYJ",
        kind: "club",
        before: "KC",
        after: "NYJ",
        day: "2027-03-08",
        team: long ?? "Waiver Wolves",
        mine: true,
        round: 7,
        draftedBy: null,
        beside: null,
        ...over,
    });
    return {
        state: "ok",
        start: "2027-03-03",
        end: "2027-03-09",
        weeks: 40,
        rows: [
            row("p1", "Ada Example", {}),
            row("p2", "Bo Sample", {
                kind: "rose",
                before: null,
                after: null,
                mine: false,
                team: long ?? "Couch Coaches",
                draftedBy: long ?? "Waiver Wolves",
            }),
        ],
    };
}

/** Answers every API call the pages make, from the fixtures. */
export async function answerAll(page, extremes, guillotine = false, fine = false, state = null) {
    await page.route("https://sleepercdn.com/**", (route) =>
        route.fulfill({ status: 200, contentType: "image/svg+xml", body: SILHOUETTE }),
    );
    await page.route("**/api/v1/**", (route) => {
        const url = new URL(route.request().url());
        const path = url.pathname;
        if (state !== null && path.endsWith("/format")) return json(route, state);
        if (path.includes("/sleeper/leagues/")) {
            if (path.endsWith("/lineup")) {
                const lineup = lineupAdvice(extremes, guillotine === true, fine);
                if (guillotine !== "out") return json(route, lineup);
                return json(route, {
                    ...lineup,
                    opponent: null,
                    best: [],
                    knockedOut: { week: 8 },
                });
            }
            if (path.endsWith("/followed")) return json(route, followedPlayers());
            if (path.endsWith("/free"))
                return json(route, freePlayers(url.searchParams.get("position")));
            if (path.endsWith("/weeks-ahead")) return json(route, weeksAhead(extremes));
            if (path.endsWith("/story")) return json(route, weekStory(extremes));
            if (path.endsWith("/preview")) return json(route, weekPreview());
            if (path.endsWith("/lineup/matchup")) return json(route, bothLineups(extremes));
            if (path.endsWith("/power")) return json(route, powerRankings(extremes));
            if (path.endsWith("/hurt")) return json(route, whoIsHurt(extremes));
            if (path.endsWith("/allowed")) return json(route, allowedByDefense());
            if (path.endsWith("/strengths")) return json(route, strengths());
            if (path.endsWith("/rivalries")) return json(route, rivalries(extremes));
            if (/\/rivalries\/\d+\/games$/.test(path)) return json(route, rivalGames());
            if (path.endsWith("/injury-luck")) return json(route, injuryLuck(extremes));
            if (path.endsWith("/history")) return json(route, history(extremes));
            if (path.endsWith("/records")) return json(route, records(extremes));
            if (path.endsWith("/past-drafts")) return json(route, pastDrafts(extremes));
            if (path.endsWith("/claims")) return json(route, claimsNight(extremes));
            if (path.endsWith("/built")) return json(route, built(extremes));
            if (path.endsWith("/awards")) return json(route, awardShelves(extremes));
            if (path.endsWith("/prizes")) return json(route, prizes(extremes));
            if (path.endsWith("/season-preview")) return json(route, seasonPreview(extremes));
            if (path.endsWith("/rules")) return json(route, leagueRules(extremes));
            if (path.endsWith("/playoff-odds")) return json(route, playoffOdds(extremes));
            if (path.endsWith("/trade-league")) return json(route, tradeLeague());
            if (path.endsWith("/trade-analysis")) return json(route, tradeAnalysis(extremes));
            if (path.endsWith("/trade-ideas")) return json(route, tradeIdeas(extremes));
            if (path.endsWith("/draft-report")) return json(route, draftReport(extremes));
            // Scouting has its own answers where a screen needs them.
            if (path.endsWith("/scouting"))
                return json(route, { detail: "Not in this test." }, 503);
            if (path.endsWith("/transactions")) return json(route, transactionsCard(extremes));
            if (path.endsWith("/activity")) return json(route, leagueActivity(extremes));
            if (!guillotine) return json(route, waiverAdvice());
            if (path.endsWith("/format")) return json(route, { guillotine: true });
            const league = guillotineLeague(extremes, guillotine === "out");
            return json(route, { ...waiverAdvice(), guillotine: league });
        }
        // The off-season card (#3046): unanswered, it shows a "Try again" of its own on the
        // first tab, which a check of another tab can still see as it opens.
        if (path === "/api/v1/league-news") return json(route, leagueNews(extremes));
        if (path === "/api/v1/nfl/games") return json(route, nflGames());
        if (path.startsWith("/api/v1/nfl/games/")) return json(route, nflBox());
        if (path.startsWith("/api/v1/sleeper/users/")) return json(route, userLeagues(extremes));
        if (path.endsWith("/stats")) return json(route, showcase("scoreboard.json"));
        if (path.endsWith("/strategies")) return json(route, showcase("strategies.json"));
        if (path.startsWith("/api/v1/keepers/sleeper/")) return json(route, keeperLeague());
        if (path === "/api/v1/keepers") return json(route, keeperPlan(extremes));
        if (path.startsWith("/api/v1/keepers/players")) return json(route, { players: [] });
        if (path.endsWith("/players") && path.startsWith("/api/v1/practice/"))
            return json(route, practicePlayers());
        if (path.startsWith("/api/v1/practice/")) return json(route, practiceState());
        return json(route, { detail: "Not in this test." }, 503);
    });
}

/** What a browser keeps of a person with a key, a chosen Sleeper league and a practice draft. */
const kept = () => ({
    "ontheclock.dashboard.v1": JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
    "ontheclock.league.v1": JSON.stringify({ leagueId: LEAGUE, username: "someone" }),
    "ontheclock.practice.v1": practiceState().draftId,
});

/** {@link kept} remembered from before: call it before the page's first `goto`. Written once a
 * tab, so what a page forgets stays forgotten when it is opened again. */
export async function rememberFirst(page) {
    await page.addInitScript((kept) => {
        if (!globalThis.location.protocol.startsWith("http")) return;
        if (globalThis.sessionStorage.getItem("otc-e2e-kept") !== null) return;
        globalThis.sessionStorage.setItem("otc-e2e-kept", "1");
        for (const [key, value] of Object.entries(kept))
            globalThis.localStorage.setItem(key, value);
    }, kept());
}

/** The same on a page that is already open, which then opens again. A walk of many screens
 * uses `rememberFirst`: loading a page is most of what it costs. */
export async function remember(page) {
    await page.evaluate((kept) => {
        for (const [key, value] of Object.entries(kept))
            globalThis.localStorage.setItem(key, value);
    }, kept());
    await page.reload();
}
