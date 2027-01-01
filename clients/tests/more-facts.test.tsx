/** The More list says how you stand (issue #1442), from what an earlier visit left here. */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  PlayoffOdds,
  PowerRankings,
  SeasonDraftReport,
  TransactionCard,
} from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { Whose } from "../src/league/kept";
import { LAST_ANSWER_KEY } from "../src/league/last-answer";
import { LeagueApp } from "../src/league/LeagueApp";
import { rememberEspnLeagues, saveChoice, type LeagueFetch } from "../src/league/load";
import { keepLines, splitLine, linesNow } from "../src/league/more-facts";
import { cardLines, draftLine, oddsLine, powerLine, rivalLine } from "../src/league/more-lines";
import { forgetAccountProbe } from "../src/site/account-probe";
import { clearSavedLeague } from "../src/site/saved-league";
import { openTab, startOn } from "./more-tabs";

afterEach(() => {
  cleanup();
  forgetAccountProbe();
  vi.unstubAllGlobals();
});

const NOW = Date.parse("2026-12-24T18:00:00Z"); // Thursday of week 16
const DAY = 86_400_000;
const LEAGUE = "1180208371531350016";
const TOKEN = "league-token-0123456789";

class Store implements TextStore {
  readonly data = new Map([["ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN })]]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

const odds = (more: Partial<PlayoffOdds>): PlayoffOdds => ({
  bracket: null,
  inSeason: true,
  mine: 3,
  playoffTeams: 6,
  readAt: "2026-12-24T00:00:00Z",
  regularWeeks: 14,
  swings: [],
  teamNames: {},
  ahead: [],
  medianGame: false,
  teams: [{ team: 3, playoffs: [0.5, 0.72, 0.8], title: [0.1, 0.1, 0.2], places: [] }],
  weeks: [1, 2, 3],
  ...more,
});
const curve = (...playoffs: number[]) =>
  odds({ teams: [{ team: 3, playoffs, title: playoffs, places: [] }] });
const inBracket = (state: "in" | "out" | "champion", outRound: string | null = null) =>
  odds({
    bracket: { teams: [{ team: 3, state, outRound, title: 0.42 }] },
  } as unknown as PlayoffOdds);

describe("the words of a headline", () => {
  it.each([
    ["up", odds({}), "80% to make it, up from 72%"],
    ["down", curve(0.6, 0.41), "41% to make it, down from 60%"],
    ["the first week", curve(0.41), "41% to make it"],
    ["the same after rounding", curve(0.411, 0.412), "41% to make it"],
    ["nearly certain", curve(0.9, 0.999), "Over 99% to make it, up from 90%"],
    [
      "an answer without a bracket",
      odds({ bracket: undefined } as never),
      "80% to make it, up from 72%",
    ],
    ["settled, in", { ...curve(0.9, 1), inSeason: false }, "You made the playoffs"],
    ["settled, out", { ...curve(0.1, 0), inSeason: false }, "You missed the playoffs"],
    ["the bracket", inBracket("in"), "42% to win the title"],
    ["out of the bracket", inBracket("out", "semifinal"), "You're out of the playoffs"],
    ["never in the bracket", inBracket("out"), "You missed the playoffs"],
    ["the champion", inBracket("champion"), "You won the title"],
    ["your team not known", odds({ mine: null }), null],
    ["no week yet", curve(), null],
  ])("playoff odds: %s", (_, body, line) => {
    expect(oddsLine(body)).toBe(line);
  });

  it.each([
    [2, 1, 3, "You're 2nd, up 1"],
    [11, -4, 7, "You're 11th, down 4"],
    [1, 0, 1, "You're 1st"],
    [3, 0, null, "You're 3rd"],
  ])("power rankings: rank %i, moved %i", (rank, movement, previousRank, line) => {
    const power = { myTeam: 3, teams: [{ team: 3, rank, movement, previousRank }] };
    expect(powerLine(power as unknown as PowerRankings)).toBe(line);
    expect(powerLine({ ...power, myTeam: undefined } as unknown as PowerRankings)).toBeNull();
  });

  const card = (luck: number, regret: number, mine?: number) =>
    ({
      mine,
      luck: {
        teams: [
          { team: 3, luck, wins: 2, losses: 1, ties: 0, pointsFor: 300 },
          { team: 5, luck: 0, wins: 3, losses: 0, ties: 0, pointsFor: 280 },
        ],
      },
      regret: { teams: [{ team: 3, regret }] },
    }) as unknown as TransactionCard;
  it("luck and lineup regret, from one answer", () => {
    expect(cardLines(card(0.84, 37, 3))).toEqual({
      standings: "You're 2nd, 2-1",
      luck: "0.8 wins better than your scores",
      regret: "37.0 pts left on the bench",
    });
    expect(cardLines(card(-1, 0, 3))).toEqual({
      standings: "You're 2nd, 2-1",
      luck: "1.0 win worse than your scores",
      regret: null,
    });
    expect(cardLines(card(-0.04, 5, 3)).luck).toBe("Your record fits your scores");
    expect(cardLines(card(2, 5))).toEqual({ standings: null, luck: null, regret: null });
    expect(cardLines({ mine: 3, luck: null, regret: null } as TransactionCard)).toEqual({
      standings: null,
      luck: null,
      regret: null,
    });
  });

  it("your draft's grade", () => {
    const report = (grade: string, myTeam?: number) =>
      ({ myTeam, teamDrafts: [{ team: 3, grade }] }) as unknown as SeasonDraftReport;
    expect(draftLine(report("B", 3))).toBe("Your draft: B");
    expect(draftLine(report("", 3))).toBeNull();
    expect(draftLine(report("B"))).toBeNull();
  });

  it("adds up your record against your leaguemates", () => {
    const pair = { teamA: 1, teamB: 2, winsA: 3, winsB: 1, ties: 1, pointsA: 1, pointsB: 1 };
    const rivalries = { pairs: [pair, { ...pair, teamA: 2, teamB: 3 }], myTeam: 2 };
    const line = (more: object) =>
      rivalLine({ ...rivalries, ...more } as unknown as Parameters<typeof rivalLine>[0]);
    expect(line({})).toBe("4-4-2 against your leaguemates");
    expect(line({ myTeam: null })).toBeNull();
    expect(line({ myTeam: 7 })).toBeNull();
  });

  it("sets a headline's figure apart where it has one", () => {
    for (const [line, figure, words] of [
      ["You're 2nd, up 1", "2nd", "up 1"],
      ["You're 11th", "11th", ""],
      ["80% to make it, up from 72%", "80%", "to make it, up from 72%"],
      ["Over 99% to make it", "Over 99%", "to make it"],
      ["Under 1% to win the title", "Under 1%", "to win the title"],
      ["37.0 pts left on the bench", "37.0 pts", "left on the bench"],
      ["1.0 win better than your scores", "1.0 win", "better than your scores"],
      ["26-18 against your leaguemates", "26-18", "against your leaguemates"],
      ["5-4-1 against your leaguemates", "5-4-1", "against your leaguemates"],
      ["Your draft: B+", "B+", "Your draft"],
    ] as const)
      expect(splitLine(line)).toEqual({ figure, words });
    for (const line of ["You beat Team 1, 128.6 to 105.0", "You missed the playoffs"])
      expect(splitLine(line)).toBeNull();
  });
});

const whose = (more: Partial<Whose> = {}): Whose => ({
  storage: new Store(),
  token: TOKEN,
  platform: "sleeper",
  leagueId: LEAGUE,
  username: "me",
  ...more,
});

describe("what is kept", () => {
  it("adds page by page, and a page can take its own back", () => {
    const mine = whose();
    expect(linesNow(mine, NOW)).toEqual({});
    keepLines(mine, { odds: "80% to make it" }, NOW);
    keepLines(mine, { luck: "Lucky", regret: "37.0 points" }, NOW);
    keepLines(mine, { odds: null }, NOW);
    expect(linesNow(mine, NOW)).toEqual({ luck: "Lucky", regret: "37.0 points" });
  });

  it("belongs to one league, one person and one key, and signing out clears it", () => {
    const mine = whose();
    keepLines(mine, { odds: "80% to make it" }, NOW);
    for (const other of [
      { leagueId: "1180208371531350017" },
      { username: "them" },
      { token: "another-token-012345" },
      { platform: "espn" as const },
    ])
      expect(linesNow({ ...mine, ...other }, NOW)).toEqual({});
    clearSavedLeague(mine.storage);
    expect(linesNow(mine, NOW)).toEqual({});
  });

  it("is gone when its week of games is over", () => {
    const mine = whose();
    keepLines(mine, { odds: "80% to make it" }, NOW);
    expect(linesNow(mine, NOW + 4 * DAY)).toEqual({ odds: "80% to make it" }); // Monday
    keepLines(mine, { luck: "Lucky" }, NOW + 6 * DAY); // Wednesday, another page
    expect(linesNow(mine, NOW + 6 * DAY)).toEqual({ luck: "Lucky" });
  });

  it("takes blocked or damaged storage as nothing kept", () => {
    const blocked: TextStore = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    keepLines(whose({ storage: blocked }), { odds: "x" }, NOW);
    expect(linesNow(whose({ storage: blocked }), NOW)).toEqual({});
    const mine = whose();
    keepLines(mine, { odds: "x" }, NOW);
    const text = mine.storage.getItem(LAST_ANSWER_KEY) ?? "";
    for (const bad of ['"line":7', `"line":"${"y".repeat(200)}"`]) {
      mine.storage.setItem(LAST_ANSWER_KEY, text.replace('"line":"x"', bad));
      expect(linesNow(mine, NOW)).toEqual({});
    }
  });
});

describe("the More list", () => {
  let asked: string[] = [];
  beforeEach(() => {
    asked = [];
  });
  /** The odds page's answer is good; every other page is "not found". */
  const fetch: LeagueFetch = (url) => {
    asked.push(url);
    return Promise.resolve(
      url.includes("/playoff-odds")
        ? { status: 200, json: () => Promise.resolve(odds({})) }
        : { status: 404, json: () => Promise.resolve({}) },
    );
  };
  function app(store: Store, view = "more") {
    if (store.getItem("ontheclock.dashboard.v1") === null)
      store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    return render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => NOW}
        tabHistory={startOn(view)}
      />,
    );
  }
  const sleeper = (): Store => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "me", name: "L" });
    return store;
  };
  const about = (id: string) => document.getElementById(`otl-about-${id}`)?.textContent;

  it("says what a page is about at first, and how you stand after a visit there", async () => {
    const store = sleeper();
    app(store);
    // The rows about games come once the league is known not to be a guillotine one.
    await waitFor(() => expect(about("odds")).toBe("Playoff and title chances."));
    void openTab("Playoff odds");
    await waitFor(() => expect(store.getItem(LAST_ANSWER_KEY)).toContain("80%"));
    void openTab("More");
    await waitFor(() => expect(about("odds")).toBe("80% to make it, up from 72%"));
    expect(about("luck")).toBe("Wins that luck gave or took.");
    const row = screen.getByRole("button", { name: "Playoff odds" });
    expect(row.getAttribute("aria-describedby")).toBe("otl-about-odds");
    expect(row.querySelector(".otl-menu-figure")?.textContent).toBe("80%");
  });

  const card = {
    mine: 3,
    moves: [],
    teams: [],
    weeksGraded: 3,
    luck: { teams: [{ team: 3, luck: 1, wins: 3, losses: 0, ties: 0, pointsFor: 300 }] },
    regret: { teams: [{ team: 3, regret: 12 }] },
  };
  const found = { status: 200, json: () => Promise.resolve(card) };
  const missing = { status: 404, json: () => Promise.resolve({}) };
  const cardReads = () => asked.filter((url) => url.includes("/transactions")).length;
  const later = () => new Promise((done) => setTimeout(done, 100));
  /** The list with a season card that answers `answer`; `more` sets it apart. */
  function list(
    store: Store,
    answer: () => Promise<{ status: number; json: () => Promise<unknown> }> = () =>
      Promise.resolve(found),
    now = NOW,
  ) {
    const serve: LeagueFetch = (url) => {
      asked.push(url);
      return url.includes("/transactions") ? answer() : Promise.resolve(missing);
    };
    return render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={serve}
        now={() => now}
        tabHistory={startOn("more")}
      />,
    );
  }

  it("reads the season card once when nothing is kept, and keeps its three headlines", async () => {
    const store = sleeper();
    list(store);
    await waitFor(() => expect(about("standings")).toBe("You're 1st, 3-0"));
    expect(about("luck")).toBe("1.0 win better than your scores");
    expect(about("regret")).toBe("12.0 pts left on the bench");
    expect(document.querySelectorAll(".otl-menu-new").length).toBe(3);
    expect(asked.some((url) => url.includes("playoff-odds"))).toBe(false);
    expect(cardReads()).toBe(1);
    cleanup();
    list(store);
    await waitFor(() => expect(about("standings")).toBe("You're 1st, 3-0"));
    await later();
    expect(cardReads()).toBe(1);
    expect(document.querySelector(".otl-menu-new")).toBeNull();
  });

  it("reads nothing when one of the three is kept", async () => {
    const store = sleeper();
    keepLines(whose({ storage: store }), { luck: "Lucky" }, NOW);
    list(store);
    await later();
    expect(cardReads()).toBe(0);
  });

  it("says nothing when the read fails, and doesn't try again on this visit", async () => {
    const store = sleeper();
    list(store, () => Promise.resolve(missing));
    await waitFor(() => expect(cardReads()).toBe(1));
    await later();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(about("luck")).toBe("Wins that luck gave or took.");
    cleanup();
    list(store);
    await later();
    expect(cardReads()).toBe(1);
  });

  it("drops an answer for a league that is no longer chosen", async () => {
    const store = sleeper();
    let answer: (value: typeof found) => void = () => undefined;
    list(store, () => new Promise((done) => (answer = done)));
    await waitFor(() => expect(cardReads()).toBe(1));
    saveChoice(store, { leagueId: "1180208371531350017", username: "me", name: "M" });
    answer(found);
    await later();
    expect(store.getItem(LAST_ANSWER_KEY) ?? "").not.toContain("1st, 3-0");
  });

  it.each([
    ["before week 1", () => sleeper(), Date.parse("2027-09-01T12:00:00Z")],
    ["between seasons", () => sleeper(), Date.parse("2027-04-01T12:00:00Z")],
    ["with no league chosen", () => new Store(), NOW],
  ])("reads nothing %s", async (_, store, now) => {
    list(store(), undefined, now);
    await later();
    expect(cardReads()).toBe(0);
  });

  it("reads nothing while the browser saves data", async () => {
    vi.stubGlobal("navigator", { userAgent: "test", connection: { saveData: true } });
    list(sleeper());
    await later();
    expect(cardReads()).toBe(0);
  });

  it("knows the ESPN league that is shown when none was picked", () => {
    const store = new Store();
    store.setItem("ontheclock.league.platform.v1", "espn");
    const leagues = { kind: "ok", leagues: [{ leagueId: "555" }] } as unknown as Parameters<
      typeof rememberEspnLeagues
    >[1];
    keepLines(
      whose({ storage: store, platform: "espn", leagueId: "555", username: null }),
      { draft: "Your draft: B" },
      NOW,
    );
    rememberEspnLeagues(store, leagues, TOKEN);
    app(store);
    expect(about("draft")).toBe("Your draft: B");
  });
});
