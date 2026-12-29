/** What people type into search, and the page each phrase must find among the first three
 * (issue #2499). A new place that takes a word from another fails here. */
import { describe, expect, it } from "vitest";

import { ENTRIES, matching } from "../src/everything/entries";
import { find, listed } from "../src/site/jump-list";

const L = "/app/league/#";
const PHRASES: readonly (readonly [string, ...string[]])[] = [
  ["trade deadline", `${L}league-rules`, `${L}trade`],
  ["draft grade", `${L}draft`],
  ["draft grades", `${L}draft`],
  ["how did my draft do", `${L}draft`],
  ["best possible draft", "/app/hindsight/"],
  ["perfect draft", "/app/hindsight/"],
  ["hindsight", "/app/hindsight/"],
  ["who won the league", `${L}league-history`, `${L}odds`],
  ["champion", `${L}league-history`],
  ["last years winner", `${L}league-history`],
  ["bracket", `${L}odds`],
  ["playoff bracket", `${L}odds`],
  ["playoff picture", `${L}odds`],
  ["seeding", `${L}odds`],
  ["magic number", `${L}odds`],
  ["injuries", "/app/teams/"],
  ["injury report", "/app/teams/"],
  ["injured", "/app/teams/"],
  ["who is hurt", "/app/teams/"],
  ["depth chart", "/app/teams/"],
  ["byes", `${L}weeks-ahead`],
  ["bye weeks", `${L}weeks-ahead`],
  ["weather", "/app/outlook/"],
  ["vegas lines", "/app/outlook/"],
  ["over under", "/app/outlook/"],
  ["odds to win", `${L}odds`],
  ["red zone", `${L}nfl-games`],
  ["tv", `${L}nfl-games`],
  ["what channel", `${L}nfl-games`],
  ["nfl scores", `${L}nfl-games`],
  ["live scores", `${L}nfl-games`, "/app/sunday/"],
  ["scoreboard", "/app/sunday/"],
  ["my team", `${L}week`, `${L}lineup`],
  ["roster", `${L}week`, `${L}lineup`],
  ["my roster", `${L}lineup`],
  ["rosters", `${L}standings`],
  ["other teams", `${L}standings`],
  ["free agents", `${L}waivers`],
  ["available players", `${L}players`],
  ["best available", `${L}players`, `${L}waivers`],
  ["waiver wire", `${L}waivers`],
  ["faab", `${L}waivers`],
  ["budget", `${L}waivers`],
  ["add drop", `${L}waivers`],
  ["trade calculator", "/app/trade-check/"],
  ["trade value", "/app/dynasty/"],
  ["trade history", `${L}moves`],
  ["transactions", `${L}moves`],
  ["recent moves", `${L}moves`],
  ["activity", `${L}moves`],
  ["lately", `${L}moves`],
  ["start or sit", "/app/start/"],
  ["start sit", `${L}lineup`],
  ["who should i start", "/app/start/"],
  ["compare players", "/app/start/"],
  ["matchup", `${L}week`],
  ["matchups", `${L}week`],
  ["opponent", `${L}week`],
  ["projections", `${L}lineup`, "/app/board/"],
  ["rankings", "/app/board/"],
  ["adp", "/app/board/"],
  ["average pick", "/app/board/"],
  ["tiers", "/app/board/"],
  ["paste rankings", "/app/board/"],
  ["my rankings", "/app/board/"],
  ["mock draft", "/app/practice/"],
  ["mock", "/app/practice/"],
  ["cheat sheet", "/app/cheatsheet/"],
  ["print", "/app/cheatsheet/"],
  ["auction", "/app/cheatsheet/", "/app/practice/"],
  ["keeper", "/app/keepers/"],
  ["draft order", "/app/draft-order/"],
  ["randomizer", "/app/draft-order/"],
  ["draft lottery", "/app/draft-order/"],
  ["alerts", "/app/account/"],
  ["notifications", "/app/account/"],
  ["phone alerts", "/app/account/"],
  ["push", "/app/account/"],
  ["sign out", "/app/account/"],
  ["log out", "/app/account/"],
  ["logout", "/app/account/"],
  ["delete account", "/app/account/"],
  ["download my data", "/app/account/"],
  ["privacy", "/app/privacy/"],
  ["extension", "/app/extension/"],
  ["chrome", "/app/extension/"],
  ["espn", "/app/extension/"],
  ["connect espn", "/app/extension/"],
  ["add league", `${L}leagues`],
  ["link league", `${L}leagues`],
  ["switch league", `${L}leagues`],
  ["dark mode", "Dark colors"],
  ["theme", "Dark colors"],
  ["bench points", `${L}regret`],
  ["points left on bench", `${L}regret`],
  ["strength of schedule", "/app/schedule/", `${L}luck`],
  ["sos", "/app/schedule/"],
  ["schedule", "/app/schedule/"],
  ["defense vs position", `${L}defenses`],
  ["points against", `${L}defenses`],
  ["easy matchups", `${L}defenses`],
  ["streaming defense", `${L}defenses`],
  ["snap counts", "/app/roles/"],
  ["snaps", "/app/roles/"],
  ["target share", "/app/roles/"],
  ["usage", "/app/roles/"],
  ["followed", `${L}players`],
  ["watch list", `${L}waivers`],
  ["watchlist", `${L}waivers`],
  ["following", `${L}waivers`],
  ["swap schedules", `${L}whatif`],
  ["what if schedule", `${L}whatif`],
  ["head to head", `${L}rivalries`],
  ["all time record", `${L}league-history`],
  ["awards", `${L}recap`],
  ["weekly recap", `${L}week-recap`],
  ["recap", `${L}week-recap`],
  ["power", `${L}power`],
  ["my draft", `${L}draft`],
  ["past draft", "/app/rewind/"],
  ["replay", "/app/rewind/"],
  ["guillotine", "/app/guillotine/"],
  ["settings", "/app/account/"],
  ["league settings", `${L}league-rules`],
  ["scoring", "/app/scoring/"],
  ["install app", "/app/account/"],
  ["home screen", "/app/account/"],
  ["help", "/app/guide/"],
  ["how does it work", "/app/guide/"],
  ["contact", "/app/problem/"],
  ["bug", "/app/problem/"],
  ["dynasty", "/app/dynasty/"],
  ["rookie", "/app/rookies/"],
  ["handcuff", "/app/handcuffs/"],
  ["zero rb", "/app/strategies/"],
];

/** Questions as people ask them, and the page that must come first, in search and in the
 * field on Everything. */
const QUESTIONS: readonly (readonly [string, string])[] = [
  ["who should I pick up", `${L}waivers`],
  ["who should I drop", `${L}waivers`],
  ["how much money do I have left", `${L}waivers`],
  ["who should I sit", `${L}lineup`],
  ["flex", `${L}lineup`],
  ["am I winning", `${L}week`],
  ["what do I need on Sunday", `${L}week`],
  ["is my player hurt", `${L}who-is-hurt`],
  ["is he playing", "/app/injuries/"],
  ["injury report", "/app/injuries/"],
  ["suspended", "/app/injuries/"],
  ["news", "/app/today/"],
  ["who won last week", `${L}week-recap`],
  ["TV schedule", `${L}nfl-games`],
  ["best defense", "/app/streamers/"],
  ["will I make the playoffs", `${L}odds`],
  ["clinched", `${L}odds`],
  ["NFL playoffs", "/app/nfl-playoffs/"],
  ["am I in last place", `${L}standings`],
  ["who has the best team", `${L}power`],
  ["how does scoring work", `${L}league-rules`],
  ["dues", `${L}prizes`],
  ["how did my draft turn out", `${L}draft`],
  ["last year's draft", `${L}past-drafts`],
  ["draft board", "/app/board/"],
  ["sleepers", "/app/board/"],
  ["when is my draft", "/app/"],
  ["rest of season", "/app/rankings/"],
  ["ROS", "/app/rankings/"],
  ["wind", "/app/outlook/"],
  ["connect Sleeper", `${L}leagues`],
  ["turn off alerts", "/app/account/"],
  ["is this trade fair", `${L}trade`],
  ["who made a trade", `${L}moves`],
  ["who is everyone adding", "/app/trending/"],
  ["hot players", "/app/trending/"],
  ["best matchup", `${L}defenses`],
  ["unlucky", `${L}luck`],
  ["other teams' rosters", `${L}all-rosters`],
  ["who do I play next week", `${L}weeks-ahead`],
  ["game log", "/app/player-stats/"],
  ["survivor", "/app/survivor/"],
  // Before a draft, and in the months without games.
  ["what day is the draft", "/app/"],
  ["draft date", "/app/"],
  ["what pick do I have", "/app/"],
  ["who goes first overall", "/app/board/"],
  ["who picks first", "/app/draft-order/"],
  ["bargains", "/app/board/"],
  ["breakouts", "/app/board/"],
  ["when to take a QB", "/app/rounds/"],
  ["when should I take a kicker", "/app/rounds/"],
  ["draft strategy", "/app/strategies/"],
  ["auction values", "/app/cheatsheet/"],
  ["my plan", "/app/board/#my-plan"],
  ["my auction plan", "/app/board/#my-plan"],
  ["queue", "/app/this-or-that/"],
  ["print my list", "/app/cheatsheet/"],
  ["how does my league draft", "/app/scouting/"],
  ["how do I draft on ESPN", "/app/extension/"],
  ["how many bench spots", `${L}league-rules`],
  ["is this PPR", `${L}league-rules`],
  ["depth chart", "/app/depth-watch/"],
  ["who won the job", "/app/depth-watch/"],
  ["when does the season start", "/app/schedule/"],
  ["2027 rankings", "/app/rankings/"],
  ["who changed teams", "/app/moves/"],
  ["free agency", "/app/moves/"],
  ["traded players", "/app/moves/"],
  ["NFL draft", "/app/draft-class/"],
  ["best rookies", "/app/rookies/"],
  ["way too early rankings", "/app/next-season/"],
  ["first round next year", "/app/next-season/"],
  ["best players last year", "/app/season-values/"],
  ["last year's stats", "/app/player-stats/"],
  ["how did I finish", "/app/career/"],
  ["season summary", "/app/season/"],
  ["final standings", `${L}standings`],
  ["who won last year", `${L}league-history`],
  ["rivals", `${L}rivalries`],
  ["dynasty rankings", "/app/dynasty/"],
  ["did your advice work", "/app/stats/"],
  ["NFL news", "/app/today/"],
];

const found = (typed: string): readonly string[] =>
  find(typed).map((place) => place.href ?? place.label);

describe("search finds what people type", () => {
  it.each(PHRASES)("%s", (typed, ...right) => {
    expect(
      found(typed)
        .slice(0, 3)
        .some((href) => right.includes(href)),
    ).toBe(true);
  });

  it.each(QUESTIONS)("%s: %s comes first", (typed, href) => {
    expect(found(typed)[0]).toBe(href);
    if (ENTRIES.some((entry) => entry.href === href)) expect(matching(typed)[0]?.href).toBe(href);
  });

  it("finds a page while its question is still being typed", () => {
    expect(found("who should i pi")).toContain(`${L}waivers`);
  });

  it("finds nothing for nonsense or a player's name", () => {
    expect(found("zzqx")).toEqual([]);
    expect(found("Chase")).toEqual([]);
    expect(found("9")).toEqual([]);
    expect(listed("Chase").map((place) => place.where)).toEqual(["Player in your league"]);
  });

  it("lets small words go unless nothing else was typed", () => {
    expect(found("the standings of my")[0]).toBe(found("standings")[0]);
    expect(found("my").length).toBeGreaterThan(0);
    expect(found("who should i start")[0]).toBe("/app/start/");
  });

  it("shows the places that fit most words when none fits them all", () => {
    expect(found("waivers zzqx")[0]).toBe(`${L}waivers`);
    expect(found("wa zzqx")).toEqual([]);
  });

  it("finds one and many of a word, and no further", () => {
    expect(found("waiver")).toContain(`${L}waivers`);
    expect(found("handcuffses")).toEqual([]);
  });
});
