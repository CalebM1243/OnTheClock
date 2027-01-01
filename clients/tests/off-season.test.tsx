/** The League page once a league's season is over. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PlayoffOdds, TransactionCard } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { keepEspnLeagues } from "../src/site/espn-names";
import { FIRST as FIRST_YEAR } from "../src/past-year/choices";
import { nextKickoff, toKickoff } from "../src/league/kickoff";
import { KIND_KEY, NO_MOVES_KEY } from "../src/league/kind";
import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_CHOICE_KEY, saveChoice, savePlatform, type LeagueFetch } from "../src/league/load";
import { ClosedTab } from "../src/league/ClosedTab";
import { looksBack, looksLeft } from "../src/league/OffSeason";
import { championOf, mySeason } from "../src/league/off-season-facts";
import { startOn } from "./more-tabs";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const OLD = "1180208371531350016";
const at = (iso: string): number => Date.parse(`${iso}T12:00:00Z`);

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const ODDS = {
  weeks: [],
  teams: [],
  swings: [],
  playoffTeams: 6,
  mine: 3,
  teamNames: { "3": "Casey's Crew", "10": "Night Shift", "5": "Fifth" },
  bracket: {
    teams: [
      { team: 3, state: "out", outRound: null },
      { team: 5, state: "out", outRound: "semifinals" },
      { team: 10, state: "champion", outRound: null },
    ],
  },
} as unknown as PlayoffOdds;

const CARD = {
  moves: [],
  weeksGraded: 17,
  teams: [{ team: 3, total: 41.26, moves: 9 }],
  luck: { teams: [{ team: 3, wins: 3, losses: 10, ties: 1, luck: -2.5 }] },
  regret: { teams: [{ team: 3, regret: 271.6, winsLost: 3 }] },
} as unknown as TransactionCard;

describe("how far off kickoff is", () => {
  it("finds the Thursday after Labor Day", () => {
    const day = (iso: string) => new Date(nextKickoff(at(iso))).toISOString().slice(0, 10);
    expect(day("2025-08-01")).toBe("2025-09-04");
    expect(day("2026-08-01")).toBe("2026-09-10");
    expect(day("2027-01-20")).toBe("2027-09-09"); // Labor Day is September 6
    expect(day("2027-12-30")).toBe("2028-09-07");
  });

  it("counts weeks, then days, and never below nothing", () => {
    expect(toKickoff(at("2027-01-20"))).toBe("About 33 weeks to kickoff");
    expect(toKickoff(at("2027-08-19"))).toBe("About 3 weeks to kickoff");
    expect(toKickoff(at("2027-08-20"))).toBe("About 20 days to kickoff");
    expect(toKickoff(at("2027-09-08"))).toBe("Kickoff is almost here");
  });
});

describe("a finished season in facts", () => {
  it("gives a best ball team nothing left on a bench", () => {
    const card = { ...CARD, regret: { ...CARD.regret, bestBall: true } } as typeof CARD;
    expect(mySeason(ODDS, card)?.bench).toBeNull();
    expect(looksBack(mySeason(ODDS, card), true).map((look) => look.id)).not.toContain("regret");
  });

  it("reads the finish, the record and one number a page", () => {
    expect(mySeason(ODDS, CARD)).toEqual({
      team: 3,
      name: "Casey's Crew",
      finish: "Missed the playoffs",
      record: "3-10-1",
      luck: -2.5,
      bench: { points: 271.6, losses: 3 },
      moves: { points: 41.26, count: 9 },
    });
    expect(championOf(ODDS)).toEqual({ team: 10, name: "Night Shift" });
    expect(mySeason({ ...ODDS, mine: 10 }, null)?.finish).toBe("Champion");
    expect(mySeason({ ...ODDS, mine: 5 }, null)?.finish).toBe("Out in the semifinals");
  });

  it("claims no finish until there is a champion, and nobody's season without a team", () => {
    const open = {
      ...ODDS,
      bracket: { teams: [{ team: 3, state: "out", outRound: null }] },
    } as unknown as PlayoffOdds;
    expect(mySeason(open, CARD)?.finish).toBeNull();
    expect(mySeason({ ...ODDS, bracket: null }, null)?.finish).toBeNull();
    expect(mySeason({ ...ODDS, mine: null }, CARD)).toBeNull();
    expect(mySeason(null, CARD)).toBeNull();
  });

  it("places you in the standings of a league without playoffs (#1409)", () => {
    const rows = [
      { team: 3, wins: 8, losses: 6, ties: 0, luck: 0, pointsFor: 1500 },
      { team: 5, wins: 9, losses: 5, ties: 0, luck: 0, pointsFor: 1400 },
      { team: 10, wins: 8, losses: 6, ties: 0, luck: 0, pointsFor: 1400 },
    ];
    const card = {
      ...CARD,
      mine: 3,
      teamNames: {},
      luck: { teams: rows },
    } as unknown as TransactionCard;
    expect(mySeason(null, card, true)?.finish).toBe("Finished 2nd of 3");
    // Odds that only failed to load claim no place.
    expect(mySeason(null, card)?.finish).toBeNull();
  });

  it("leaves out Who's left where ESPN no longer answers it", () => {
    expect(looksBack(null, false, false).map((l) => l.id)).toEqual(["moves", "draft"]);
    expect(looksBack(null, false).map((l) => l.id)).toContain("who");
  });

  it("lists only the pages it has something for", () => {
    expect(looksBack(null, true).map((l) => l.id)).toEqual([
      "moves",
      "draft",
      "rivalries",
      "history",
      "records",
    ]);
    // A guillotine league has no head-to-head games to look back at.
    const chopped = looksBack(mySeason(ODDS, CARD), false);
    expect(chopped.map((l) => l.id)).toEqual(["who", "regret", "moves", "draft"]);
    expect(chopped[1]?.about).toBe("Points your best lineup would have added");
    const all = looksBack(mySeason(ODDS, CARD), true);
    expect(all.map((l) => l.id)).toEqual([
      "luck",
      "regret",
      "moves",
      "draft",
      "rivalries",
      "history",
      "records",
    ]);
    expect(all.map((l) => l.figure?.text)).toEqual([
      "-2.5",
      "272",
      "+41.3",
      undefined,
      undefined,
      undefined,
      undefined,
    ]);
  });
});

const reply = (status: number, body: unknown = {}) =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

interface Server {
  readonly format?: object;
  readonly odds?: PlayoffOdds | null;
  readonly card?: TransactionCard | null;
  readonly story?: object;
  readonly detail?: string;
}

function server(ask: Server): LeagueFetch {
  return (url) => {
    if (url.includes("/format")) return reply(200, ask.format);
    if (url.includes("/users/me/leagues")) return reply(200, []);
    if (url.includes("/playoff-odds")) return ask.odds ? reply(200, ask.odds) : reply(503);
    if (url.includes("/story")) return ask.story ? reply(200, ask.story) : reply(503);
    if (url.includes("/transactions")) return ask.card ? reply(200, ask.card) : reply(503);
    return reply(409, { detail: ask.detail ?? "this league is not playing this season" });
  };
}

const counted =
  (fetch: LeagueFetch, seen: string[]): LeagueFetch =>
  (url, init) => {
    seen.push(url);
    return fetch(url, init);
  };

function open(
  ask: Server,
  now: string,
  tab = "week",
  seen: string[] = [],
  store = new Store(),
): Store {
  saveChoice(store, { leagueId: OLD, username: "me", name: "Office" });
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={counted(server(ask), seen)}
      now={() => at(now)}
      tabHistory={startOn(tab)}
    />,
  );
  return store;
}

const over = { status: "complete", name: "Office", draftId: "55" };

describe("a league whose season is over", () => {
  it("shows how it ended, a number for each look-back page, and what comes next", async () => {
    open({ format: over, odds: ODDS, card: CARD }, "2027-01-20");
    await screen.findByText("Missed the playoffs");
    screen.getByText("3-10-1");
    screen.getByText("Night Shift");
    screen.getByRole("heading", { name: "About 33 weeks to kickoff" });
    screen.getByRole("button", { name: "Off-season" });
    screen.getByRole("heading", { level: 1, name: "Off-season" });
    await waitFor(() => expect(document.title).toBe("Off-season · League · Handcuff"));
    expect(screen.getByRole("link", { name: /Player tiers/ }).getAttribute("href")).toBe(
      "/app/board/",
    );
    const past = screen.getByRole("link", { name: /Draft a past year/ });
    expect(past.getAttribute("href")).toBe("/app/past-year/");
    expect(past.textContent).toContain(`Any season since ${FIRST_YEAR}`);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("tells the season once: with the minute's card, the list is the league's own", async () => {
    const team = (id: number, started: number) => ({
      team: id,
      started,
      could: { drafted: started - 100, added: 150, traded: 50 },
      best: {},
    });
    const card = { ...CARD, season: 2026, gap: [team(3, 1300), team(10, 1480)] };
    const store = open({ format: over, odds: ODDS, card: card }, "2027-01-20");
    const list = await screen.findByRole("region", { name: "Your league" });
    expect([...list.querySelectorAll("strong:first-child")].map((s) => s.textContent)).toEqual([
      "Luck", // The champion scored more, so the card above has no word on the schedule.
      "Rivalries",
      "League history",
      "Record book",
      "How teams were built",
    ]);
    expect(screen.queryByRole("heading", { name: "Your season in numbers" })).toBeNull();
    // The next visit has History as a tab: no row says it again (issue #3217).
    cleanup();
    open({ format: over, odds: ODDS, card: card }, "2027-01-20", "week", [], store);
    const next = await screen.findByRole("region", { name: "Your league" });
    screen.getByRole("button", { name: "History" });
    expect(next.textContent).toContain("Record book");
    expect(next.textContent).not.toContain("League history");
    fireEvent.click(screen.getByRole("button", { name: /^Lineups/ }));
    await waitFor(() => expect(screen.queryByText("Missed the playoffs")).toBeNull());
  });

  it("leaves Luck to the card when it speaks of the schedule", () => {
    const ids = (said: boolean) =>
      looksLeft(looksBack(mySeason(ODDS, CARD), true), said).map((look) => look.id);
    expect(ids(true)).toEqual(["rivalries", "history", "records", "built"]);
    expect(ids(false)[0]).toBe("luck");
  });

  it("says you won when you did, once", async () => {
    open({ format: over, odds: { ...ODDS, mine: 10 }, card: CARD }, "2027-01-20");
    await screen.findByText("You won the title");
    expect(screen.queryByText(/won the title\./)).toBeNull();
  });

  it("opens a look-back page from its row, and the first tab keeps its name", async () => {
    open({ format: over, odds: ODDS, card: CARD }, "2027-01-20");
    fireEvent.click(await screen.findByRole("button", { name: /Left on your bench/ }));
    await waitFor(() => expect(screen.queryByText("Missed the playoffs")).toBeNull());
    screen.getByRole("button", { name: "Off-season" });
  });

  it("says where you came in a guillotine league (#1618)", async () => {
    const story = {
      ...{ week: 17, finishedWeeks: [17], games: [], awards: [], table: [], nextGames: [] },
      ...{ recap: { headline: "", chat: "", ai: "", games: [] }, guillotine: true, mine: 3 },
      champion: { team: 10, name: "Night Shift", points: null },
      finishes: [{ team: 3, name: "Casey's Crew", place: 6, of: 17, outWeek: 12 }],
    };
    open(
      {
        format: { ...over, guillotine: true },
        card: { ...CARD, luck: null, mine: 3 },
        story,
      },
      "2027-01-20",
    );
    await screen.findByText("You finished 6th of 17, out in week 12");
    expect(screen.getByText("Night Shift").parentElement?.textContent).toBe(
      "Night Shift is the last one standing.",
    );
    expect(screen.queryByText(/won the title/)).toBeNull();
  });

  it("still leads somewhere when neither answer comes", async () => {
    open({ format: over }, "2027-01-20");
    await screen.findByText("All its games are played.");
    screen.getByRole("button", { name: "See the season recap" });
    screen.getByRole("button", { name: /Draft vs reality/ });
    expect(screen.queryByText("Luck")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows your numbers in a league without playoffs, from the report card (#1409)", async () => {
    open({ format: over, card: { ...CARD, mine: 3 } }, "2027-01-20");
    await screen.findByText("3-10-1");
    screen.getByRole("button", { name: /Left on your bench/ });
    expect(screen.queryByText("All its games are played.")).toBeNull();
  });

  it("works for an ESPN league, from the page's own answer", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "4455");
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    const urls: string[] = [];
    const rest = server({
      odds: ODDS,
      card: CARD,
      detail: "This league's season ended after week 17. The pages under More still work.",
    });
    const kept = { leagueId: "4455", season: 2026, seasonOver: true, readAt: "2027-01-05" };
    const fetch: LeagueFetch = (url, init) => {
      urls.push(url);
      return url.endsWith("/api/v1/espn/leagues") ? reply(200, [kept]) : rest(url, init);
    };
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => at("2027-01-20")}
        tabHistory={startOn("week")}
      />,
    );
    await screen.findByText("Missed the playoffs");
    expect(urls.some((u) => u.includes("/espn/leagues/4455/playoff-odds"))).toBe(true);
    expect(urls.some((u) => u.includes("/users/"))).toBe(false);
  });
});

describe("the road to the draft under how the season ended (#2706)", () => {
  const road = { name: "Road to the draft" };

  it("is there in the road's months, after the ending and before the numbers", async () => {
    open({ format: over, odds: ODDS, card: CARD }, "2027-03-15");
    const card = await screen.findByRole("heading", road);
    const titles = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(titles.indexOf(card.textContent)).toBe(titles.indexOf("This season is over") + 1);
    screen.getByRole("link", { name: "See who changed clubs" });
  });

  it("is away in January and after August", async () => {
    for (const day of ["2027-01-20", "2027-09-01"]) {
      open({ format: over, odds: ODDS, card: CARD }, day);
      await screen.findByText("Missed the playoffs");
      await new Promise((resolve) => setTimeout(resolve, 20));
      expect(screen.queryByRole("heading", road)).toBeNull();
      cleanup();
    }
  });
});

describe("Lineup, Waivers and Trades with no games to play", () => {
  it.each([
    ["lineup", "Lineups open"],
    ["waivers", "Waivers open"],
    ["trade", "Trades open"],
  ])("say on %s when they open, and lead to the Off-season page", async (tab, opens) => {
    open({ format: over, odds: ODDS, card: CARD }, "2027-05-20", tab);
    await screen.findByRole("heading", { name: "This season is over" });
    screen.getByText(`${opens} again with week 1.`);
    screen.getByText(/About 16 weeks to kickoff\./);
    fireEvent.click(screen.getByRole("button", { name: "Go to Off-season" }));
    await screen.findByText("Missed the playoffs");
  });
});

describe("what the closed tabs offer (#2819)", () => {
  const rowNames = (): string[] =>
    [...document.querySelectorAll(".otl-menu li strong")].map((name) => name.textContent ?? "");
  const rows = (names: string[]) => waitFor(() => expect(rowNames()).toEqual(names));

  interface Closed {
    readonly tab: string;
    readonly platform?: "sleeper" | "espn" | "yahoo";
    readonly play?: boolean | "best";
    readonly noMoves?: string;
    readonly ask?: Server;
  }

  function closed({ tab, platform = "sleeper", play, noMoves, ask = {} }: Closed) {
    const store = new Store();
    const league = platform === "espn" ? "4455" : OLD;
    if (platform === "espn") store.setItem(ESPN_CHOICE_KEY, league);
    else saveChoice(store, { leagueId: OLD, username: "me", name: "Office" });
    if (play !== undefined) {
      store.setItem(KIND_KEY, JSON.stringify({ [`${platform}:${league}`]: play }));
    }
    if (noMoves !== undefined) {
      store.setItem(NO_MOVES_KEY, JSON.stringify({ [`${platform}:${league}`]: noMoves }));
    }
    const opened: string[] = [];
    render(
      <ClosedTab
        serverUrl="https://x.test"
        storage={store}
        fetch={server(ask)}
        token={TOKEN}
        platform={platform}
        now={() => at("2027-01-20")}
        onOpenTab={(id) => opened.push(id)}
        onKey={() => undefined}
        tab={tab}
        leagueId={league}
        message="This season is over"
      />,
    );
    return opened;
  }

  it.each([
    ["sleeper", "lineup", ["Left on your bench", "What if", "All-league team"]],
    ["sleeper", "waivers", ["Trades and pickups", "Waiver results"]],
    ["sleeper", "trade", ["Trades and pickups", "What if", "Rivalries"]],
    ["espn", "waivers", ["Trades and pickups"]],
  ] as const)("on %s %s lists its pages", async (platform, tab, names) => {
    closed({ platform, tab, play: false });
    await rows([...names]);
  });

  it.each([
    ["a guillotine league", true, "lineup", ["Left on your bench", "All-league team"]],
    ["a guillotine league", true, "trade", ["Trades and pickups"]],
    ["best ball", "best", "lineup", ["What if", "All-league team"]],
  ] as const)("leaves out what %s can't have (%s, %s)", async (_, play, tab, names) => {
    closed({ tab, play });
    await rows([...names]);
  });

  it("leaves out trades and pickups a league never had", async () => {
    closed({ tab: "trade", play: false, noMoves: "tp" });
    await rows(["Rivalries"]);
  });

  it("keeps the one card for Yahoo and for a page under More", () => {
    closed({ platform: "yahoo", tab: "trade" });
    screen.getByText("Trades open again with week 1.", { exact: false });
    expect(rowNames()).toEqual([]);
    cleanup();
    closed({ tab: "regret" });
    screen.getByText("This page opens again with week 1.", { exact: false });
    expect(rowNames()).toEqual([]);
  });

  it("opens a page from its row", async () => {
    const opened = closed({ tab: "lineup", play: false });
    fireEvent.click(await screen.findByRole("button", { name: /All-league team/ }));
    expect(opened).toEqual(["all-league"]);
  });

  it("puts your figures on the bench and moves rows", async () => {
    closed({ tab: "lineup", play: false, ask: { odds: ODDS, card: CARD } });
    await screen.findByText("272");
    screen.getByText("3 losses your best lineup would have won");
    cleanup();
    closed({ tab: "trade", play: false, ask: { odds: ODDS, card: CARD } });
    await screen.findByText("What your 9 moves added");
  });

  it("stands without figures while they are read, and when the reads fail", async () => {
    closed({ tab: "lineup", play: false });
    await rows(["Left on your bench", "What if", "All-league team"]);
    expect(document.querySelector(".otl-menu li")?.textContent).not.toContain("points will");
    expect(screen.queryByText("272")).toBeNull();
  });

  it("reads each answer once when moving between the tabs", async () => {
    const seen: string[] = [];
    open({ format: over, odds: ODDS, card: CARD }, "2027-05-20", "lineup", seen);
    await screen.findByText("272");
    fireEvent.click(screen.getByRole("button", { name: "Trades" }));
    await screen.findByText("What your 9 moves added");
    fireEvent.click(screen.getByRole("button", { name: "Go to Off-season" }));
    await screen.findByText("Missed the playoffs");
    for (const path of ["/playoff-odds", "/transactions"]) {
      expect(seen.filter((url) => url.includes(path))).toHaveLength(1);
    }
  });
});

describe("under a finished season's Lineup", () => {
  it("offers no weeks ahead", async () => {
    const detail = "This league's season ended after week 17. The pages under More still work.";
    const seen: string[] = [];
    open({ format: { status: "in_season" }, detail }, "2027-01-20", "lineup", seen);
    await screen.findByRole("heading", { name: "This season is over" });
    await new Promise((done) => setTimeout(done, 50)); // the page below is told after the card
    expect(seen.some((url) => url.includes("/lineup"))).toBe(true);
    expect(screen.queryByRole("button", { name: "Weeks ahead" })).toBeNull();
  });
});

describe("one name for the first tab (#2819)", () => {
  const firstTab = (): string =>
    screen.getByRole("group", { name: "Section" }).querySelector("button")?.textContent ?? "";
  const name = (label: string) => waitFor(() => expect(firstTab()).toBe(label));

  function visit(store: Store, ask: Server, tab: string, platform = "sleeper"): void {
    cleanup();
    if (platform === "sleeper")
      saveChoice(store, { leagueId: OLD, username: "me", name: "Office" });
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={server(ask)}
        now={() => at("2027-01-20")}
        tabHistory={startOn(tab)}
      />,
    );
  }

  it("is Off-season when a page under More opens first", async () => {
    const store = new Store();
    visit(store, { format: over }, "regret");
    await name("Off-season");
    expect(store.getItem("ontheclock.league.over.v1")).toContain(OLD);
  });

  it("stays after a reload, before anything is read, and not for another league", async () => {
    const store = new Store();
    visit(store, { format: over }, "lineup");
    await name("Off-season");
    visit(store, {}, "regret");
    expect(firstTab()).toBe("Off-season");
    cleanup();
    saveChoice(store, { leagueId: "1180208371531350099", username: "me", name: "Other" });
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={server({})}
        now={() => at("2027-01-20")}
        tabHistory={startOn("regret")}
      />,
    );
    expect(firstTab()).toBe("This week");
  });

  it("is forgotten once the gate reads any other state", async () => {
    const store = new Store();
    visit(store, { format: over }, "lineup");
    await name("Off-season");
    visit(store, { format: { status: "in_season", name: "Office" } }, "lineup");
    await name("This week");
    expect(store.getItem("ontheclock.league.over.v1")).toBe("[]");
  });

  it("is kept per season for an ESPN league, which keeps its id", () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "4455");
    const listed = (season: number) =>
      keepEspnLeagues(store, [{ id: "4455", season, name: "Office" }]);
    listed(2026);
    store.setItem("ontheclock.league.over.v1", JSON.stringify(["espn:4455:2026"]));
    visit(store, {}, "regret", "espn");
    expect(firstTab()).toBe("Off-season");
    cleanup();
    listed(2027);
    visit(store, {}, "regret", "espn");
    expect(firstTab()).toBe("This week");
  });
});
