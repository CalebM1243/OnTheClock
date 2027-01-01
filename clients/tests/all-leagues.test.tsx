/** The page of all leagues (issue #1348): which jobs it shows, their order, and what a
 * league that can't be read does to the others. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, WaiverAdvice } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import {
  BUSY_MS,
  inOrder,
  KEEP_MS,
  MAX_READ,
  NO_TEAM,
  weekFrom,
  type LeagueWeek,
  type MyLeague,
} from "../src/league/all-leagues";
import {
  COUNT_KEY,
  countAgain,
  countIsOld,
  hasSeveral,
  myUsername,
  rememberCount,
  sawList,
} from "../src/league/league-count";
import { forgetWeeks } from "../src/league/AllLeagues";
import { keptHeight, ORDER_KEY, readOrder } from "../src/league/card-order";
import { LeagueApp } from "../src/league/LeagueApp";
import { loadLeagueSheet } from "../src/league/more-loader";
// This week's side cards are a script of their own, loaded in real time on a wide page: a
// test on the fake clock would otherwise wait for it to be built (#2952).
import "../src/league/WeekSide";
import { forgetLastWeek } from "../src/league/news-day";
import { RAIN_RETRY_MS } from "../src/league/lineup-words";
import { ESPN_REOPEN, loadChoice, saveChoice, SLEEPER_404, TOO_MANY } from "../src/league/load";

const id = (n: number): string => `11802083715313500${n + 10}`;
const espnId = (n: number): string => `${1754690 + n}`;
const NOW = Date.parse("2026-12-24T19:20:00Z");
const TOKEN = "league-token-0123456789";
const SUNDAY = "2026-12-27T18:00:00Z";
const FRIDAY = "2026-12-25T21:30:00Z";

const player = (name: string, kickoff: string) => ({
  playerId: name,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  projected: 10,
  low: 3,
  high: 18,
  locked: false,
  rain: false,
  counted: null,
  kickoff,
});

/** A lineup with one change to make before `kickoff`, or none. */
function lineup(team: string, kickoff: string | null, more: Partial<LineupOut> = {}): LineupOut {
  const change = (at: string) => ({
    start: player(`${team} Starter`, at),
    sit: player(`${team} Sitter`, at),
    pointsChange: 3.4,
    oddsChange: 0.02,
    moves: [],
  });
  return {
    week: 16,
    team,
    opponent: "Rams",
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: kickoff === null,
    oddsSet: 0.65,
    oddsBest: 0.68,
    oddsIfTheyFix: null,
    pointsSet: 96.4,
    pointsBest: 110.2,
    weeklySource: "sleeper",
    opponentPoints: 118.6,
    holes: [],
    changes: kickoff === null ? [] : [change(kickoff)],
    upside: null,
    closeCalls: [],
    best: [{ slot: "RB", player: player("Anyone", SUNDAY) }],
    projectionsAt: "2026-12-24T12:00:00Z",
    rainPending: false,
    ...more,
  };
}

const waivers = (more: Partial<WaiverAdvice> = {}): WaiverAdvice => ({
  season: 2026,
  played: [],
  lookAgain: null,
  guillotine: null,
  week: 16,
  budgetLeft: null,
  projectionsAt: "2026-12-24T12:00:00Z",
  starters: [],
  roster: [],
  moves: [],
  streams: [],
  linesAt: null,
  injuriesAt: null,
  hasDefenders: false,
  weeklySource: "sleeper",
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  trendingAt: null,
  newsWindow: null,
  refreshSeconds: null,
  alerts: [],
  irReturns: [],
  resting: [],
  trending: [],
  keepsPlayers: true,
  ...more,
});

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem = (key: string): string | null => this.data.get(key) ?? null;
  setItem = (key: string, value: string): void => void this.data.set(key, value);
}

type Reply = readonly [status: number, body?: unknown];
interface League {
  readonly site: "sleeper" | "espn";
  readonly name: string;
  readonly listed?: Record<string, unknown>;
  readonly lineup?: () => Reply;
  readonly waivers?: () => Reply;
}

/** A server with these leagues, and every address it was asked for. */
function server(leagues: Readonly<Record<string, League>>) {
  const urls: string[] = [];
  const of = (site: string) => Object.entries(leagues).filter(([, l]) => l.site === site);
  const reply = (url: string): Reply => {
    if (/\/users\/[^/]+\/leagues/.test(url)) {
      const row = ([leagueId, l]: [string, League]) => ({
        leagueId,
        name: l.name,
        teams: 12,
        guillotine: false,
        draftId: null,
        draftStart: null,
        status: "in_season",
        ...l.listed,
      });
      return [200, of("sleeper").map(row)];
    }
    if (url.endsWith("/practice/espn-leagues")) {
      return [200, of("espn").map(([leagueId, l]) => ({ leagueId, name: l.name, ...l.listed }))];
    }
    if (url.endsWith("/api/v1/espn/leagues")) {
      const row = ([leagueId, l]: [string, League]) => ({
        leagueId,
        season: 2026,
        readAt: "2026-12-24T19:00:00Z",
        drafted: true,
        seasonOver: false,
        ...l.listed,
      });
      return [200, of("espn").map(row)];
    }
    const one = /\/leagues\/([^/]+)\/(lineup|waivers)/.exec(url);
    const league = one === null ? undefined : leagues[one[1] as string];
    if (league === undefined) return url.includes("practice") ? [200, []] : [404];
    return one?.[2] === "lineup"
      ? (league.lineup?.() ?? [200, lineup(league.name, null)])
      : (league.waivers?.() ?? [200, waivers()]);
  };
  return {
    urls,
    weeks: () => urls.filter((url) => /\/(lineup|waivers)/.test(url)).length,
    fetch: (url: string) => {
      urls.push(url);
      const [status, body] = reply(url);
      return Promise.resolve({ status, json: () => Promise.resolve(body ?? {}) });
    },
  };
}

/** The League page as a visit by someone known to be in several leagues. */
function visit(at: ReturnType<typeof server>, several = true, now = () => NOW): Store {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  saveChoice(store, { leagueId: id(80), username: "me", name: "Chosen" });
  if (several) store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
  render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={at.fetch} now={now} />);
  return store;
}

/** The listed leagues' cards (not the one for the league used last, shown when unlisted). */
const cards = (): HTMLElement[] => [
  ...document.querySelectorAll<HTMLElement>(".ola-card:not(.ola-last)"),
];
const names = (): string[] => cards().map((c) => c.querySelector("h2")?.textContent ?? "");
const said = (name: string): string => {
  const card = cards().find((c) => c.querySelector("h2")?.textContent === name);
  return (card?.textContent ?? "").replace(/\s+/g, " ").trim();
};
const sum = (): string => document.querySelector(".ola-sum")?.textContent ?? "";

beforeEach(forgetWeeks);
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const change = (name: string, kickoff: string): League => ({
  site: "sleeper",
  name,
  lineup: () => [200, lineup(name, kickoff)],
});

describe("the page of all leagues", () => {
  it("puts the league that locks first on top, then the calm one, on both sites", async () => {
    const calm: League = { site: "sleeper", name: "Calm" };
    visit(
      server({
        [id(1)]: calm,
        [id(2)]: change("Sunday", SUNDAY),
        [espnId(3)]: { ...change("Friday", FRIDAY), site: "espn" },
      }),
    );
    await waitFor(() => expect(sum()).toBe("2 of 3 leagues need something"));
    await waitFor(() => expect(names()).toEqual(["Friday", "Sunday", "Calm"]));
    expect(said("Friday")).toMatch(/ESPNBefore Fri \d+:30 PM/);
    expect(said("Friday")).toMatch(/Start Friday Starter\s*Sit Friday Sitter\s*\+3\.4 pts/);
    expect(said("Friday")).toContain("65% to win");
    expect(said("Calm")).toContain("All set");
  });

  it("opens a league's own This week on a tap, whose first job is the same", async () => {
    const at = server({ [id(1)]: change("One", SUNDAY), [id(2)]: change("Two", FRIDAY) });
    const store = visit(at);
    await waitFor(() => expect(sum()).toBe("Both leagues need something"));
    expect(loadChoice(store)?.leagueId).toBe(id(80)); // looking chooses nothing
    fireEvent.click(screen.getByRole("button", { name: "Two" }));
    expect(loadChoice(store)?.leagueId).toBe(id(2));
    await screen.findByRole("heading", { name: "Do now, week 16" });
    const first = document.querySelector(".otl-job")?.textContent ?? "";
    expect(first).toContain("Start Two Starter");
    expect(first).toContain("Sit Two Sitter");
  });

  it("opens a player from a card as that card's league has him, choosing nothing", async () => {
    const at = server({ [id(1)]: change("One", SUNDAY), [id(2)]: change("Two", FRIDAY) });
    const store = visit(at);
    await waitFor(() => expect(sum()).toBe("Both leagues need something"));
    const picture = screen.getByRole("button", { name: "Two Starter, player details" });
    // Not the whole card: the league's name must stay tappable.
    expect(picture.dataset.alone).toBe("true");
    fireEvent.click(picture);
    await screen.findByRole("dialog");
    await waitFor(() =>
      expect(at.urls.some((url) => url.includes(`/leagues/${id(2)}/players/`))).toBe(true),
    );
    expect(loadChoice(store)?.leagueId).toBe(id(80));
  });

  it("shows the others when one league fails, and reads that one again", async () => {
    let up = false;
    const broken: League = {
      site: "sleeper",
      name: "Broken",
      lineup: () => (up ? [200, lineup("Broken", SUNDAY)] : [500]),
      waivers: () => (up ? [200, waivers()] : [500]),
    };
    visit(server({ [id(1)]: broken, [id(2)]: change("Fine", SUNDAY) }));
    await waitFor(() => expect(sum()).toBe("1 league needs something, 1 not read this week"));
    expect(said("Broken")).toContain("We couldn't load this league.");
    expect(said("Fine")).toContain("Start Fine Starter");
    up = true;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(said("Broken")).toContain("Start Broken Starter"));
  });

  /** The card for the league used last, saved by `visit` and in none of these lists. */
  const last = () => screen.findByRole("button", { name: "Chosen" });

  it.each([
    ["the lists answer 502", (): Promise<never> | null => null, 502],
    ["the lists don't answer", (): Promise<never> => new Promise<never>(() => undefined), 200],
  ])("still opens the league used last when %s", async (_, held, status) => {
    const at = server({ [id(1)]: change("A", SUNDAY), [id(2)]: change("B", SUNDAY) });
    const fetch = (url: string) =>
      /\/users\/|espn.?leagues|espn\/leagues/.test(url)
        ? (held() ?? Promise.resolve({ status, json: () => Promise.resolve({}) }))
        : at.fetch(url);
    visit({ ...at, fetch });
    fireEvent.click(await last());
    await waitFor(() => expect(document.querySelector(".ola")).toBeNull());
  });

  it("says no leagues were found, and still opens the one used last", async () => {
    visit(server({}));
    expect(await screen.findByText("We didn't find any leagues for you this season.")).toBeTruthy();
    fireEvent.click(await last());
    await waitFor(() => expect(document.querySelector(".ola")).toBeNull());
  });

  it("adds no card when the league used last is in the list", async () => {
    visit(server({ [id(80)]: change("Chosen", SUNDAY), [id(2)]: change("B", SUNDAY) }));
    await waitFor(() => expect(names()).toHaveLength(2));
    expect(document.querySelector(".ola-last")).toBeNull();
  });

  it("adds no card for last year's league once it is renewed (#1617)", async () => {
    const renewed = { ...change("Chosen", SUNDAY), listed: { previousLeagueId: id(80) } };
    visit(server({ [id(81)]: renewed, [id(2)]: change("B", SUNDAY) }));
    await waitFor(() => expect(names()).toHaveLength(2));
    expect(document.querySelector(".ola-last")).toBeNull();
  });

  it("finishes its look at ten leagues when one of them turns out finished", async () => {
    const over = (): Reply => [409, { detail: "this league's season is over" }];
    const many: Record<string, League> = {};
    for (let i = 1; i <= 11; i++) many[id(i)] = change(`L${i}`, SUNDAY);
    many[id(2)] = { site: "sleeper", name: "Over", lineup: over, waivers: over };
    const at = server(many);
    visit(at);
    await waitFor(() => expect(sum()).toBe("9 of 9 leagues need something"));
    expect(at.weeks()).toBe(20);
    expect(said("L11")).toContain("Check this league");
    expect(screen.getByText("1 finished league")).toBeTruthy();
  });

  it("asks for the key when it is refused after the list has loaded", async () => {
    const refused = (): Reply => [401];
    const shut: League = { site: "sleeper", name: "Shut", lineup: refused, waivers: refused };
    visit(server({ [id(1)]: shut, [id(2)]: shut }));
    expect(await screen.findByLabelText("Access key")).toBeTruthy();
    await waitFor(() => expect(document.querySelector(".ola-wait")).toBeNull());
    expect(document.querySelector(".ola-sum")).toBeNull();
  });

  /** Two leagues with something to do, looked at again after three days, when both answer
   * `later`. */
  async function lookedAtAgain(later: Reply): Promise<void> {
    let now = NOW;
    let changed = false;
    const one = (name: string): League => ({
      ...change(name, SUNDAY),
      lineup: () => (changed ? later : [200, lineup(name, SUNDAY)]),
      waivers: () => (changed ? later : [200, waivers()]),
    });
    const at = server({ [id(1)]: one("A"), [id(2)]: one("B") });
    visit(at, true, () => now);
    await waitFor(() => expect(sum()).toBe("Both leagues need something"));
    changed = true;
    now += 3 * 86_400_000;
    document.dispatchEvent(new Event("visibilitychange"));
    await waitFor(() => expect(at.weeks()).toBe(8));
  }

  it("takes old advice down when the read turns out to be last week's", async () => {
    await lookedAtAgain([409, { detail: "This is last week." }]);
    await waitFor(() => expect(said("A")).toContain("This is last week."));
    expect(said("A")).not.toContain("Start A Starter");
  });

  it("keeps the advice that is up when a later answer is lost", async () => {
    await lookedAtAgain([500]);
    await waitFor(() => expect(said("A")).toContain("Start A Starter"));
  });

  it("asks for the key when it is refused on a later look", async () => {
    await lookedAtAgain([401]);
    expect(await screen.findByLabelText("Access key")).toBeTruthy();
  });

  it("does not look calm when no league loads", async () => {
    const down = (name: string): League => ({
      site: "sleeper",
      name,
      lineup: () => [500],
      waivers: () => [500],
    });
    visit(server({ [id(1)]: down("A"), [id(2)]: down("B") }));
    await waitFor(() => expect(sum()).toBe("Your leagues didn't fully load"));
  });

  it("calls a team without a name yours, and a named one by its name", async () => {
    const mine = (team: string) => (): Reply => [200, { ...lineup("One", SUNDAY), team }];
    visit(
      server({
        [id(1)]: { site: "sleeper", name: "Unnamed", lineup: mine("Team 10") },
        [id(2)]: { site: "sleeper", name: "Named", lineup: mine("Gridiron Gurus") },
      }),
    );
    await waitFor(() => expect(sum()).toBe("Both leagues need something"));
    const teams = [...document.querySelectorAll(".ola-match .ola-words strong")];
    expect(teams.map((one) => one.textContent).sort()).toEqual(["Gridiron Gurus", "You"]);
  });

  it("never says all set when a part is missing", async () => {
    const part: League = { site: "sleeper", name: "Part", waivers: () => [500] };
    visit(server({ [id(1)]: part, [id(2)]: { site: "sleeper", name: "Calm" } }));
    await waitFor(() => expect(sum()).toBe("1 of 2 leagues didn't fully load"));
    expect(said("Part")).toContain("Your waiver moves didn't load.");
    expect(said("Part")).not.toContain("All set");
  });

  it("shows when an undrafted league drafts, and folds the finished ones away", async () => {
    const draftDate = Date.parse("2027-01-09T01:00:00Z");
    const at = server({
      [espnId(1)]: { site: "espn", name: "Later", listed: { drafted: false, draftDate } },
      [id(2)]: { site: "sleeper", name: "Done", listed: { status: "complete" } },
      [id(3)]: change("Now", SUNDAY),
      [id(4)]: { site: "sleeper", name: "No date", listed: { status: "pre_draft" } },
      [id(5)]: { site: "sleeper", name: "Tonight", listed: { status: "drafting" } },
    });
    visit(at);
    await waitFor(() => expect(sum()).toBe("1 league needs something"));
    await waitFor(() =>
      expect(names().slice(0, 4)).toEqual(["Now", "Later", "No date", "Tonight"]),
    );
    expect(said("Later")).toMatch(/Drafts \w{3}, Jan [89], \d+:00 [AP]M/);
    expect(said("No date")).toContain("Hasn't drafted yet");
    expect(said("Tonight")).toContain("Drafting now");
    const fold = screen.getByText("1 finished league").closest("details") as HTMLElement;
    expect(fold.hasAttribute("open")).toBe(false);
    expect(within(fold).getByText("Done")).toBeTruthy();
    expect(at.weeks()).toBe(2); // only the league with a week to read
  });

  it("says the chance to survive in a guillotine league, and lists its claim", async () => {
    const survive = {
      chanceSet: 0.88,
      chanceBest: 0.88,
      chanceIfTheyFix: null,
      teams: [],
      teamsLeft: 5,
      lastWeek: false,
    };
    const odds = { oddsSet: null, oddsBest: null, opponent: null, opponentPoints: null };
    const out: League = {
      site: "sleeper",
      name: "Chop",
      lineup: () => [200, lineup("Chop", null, { ...odds, survive })],
    };
    visit(server({ [id(1)]: out, [id(2)]: change("Two", SUNDAY) }));
    await waitFor(() => expect(said("Chop")).toContain("88% to survive"));
    expect(said("Chop")).toContain("Projected 96.4 · 5 teams left");
    expect(said("Chop")).not.toContain("to win");
  });

  it("has no lineup jobs for best ball, and says nothing when the odds aren't known", async () => {
    const best: League = {
      site: "sleeper",
      name: "Best",
      lineup: () => [200, lineup("Best", null, { fine: false, oddsSet: null, oddsBest: null })],
    };
    visit(server({ [id(1)]: best, [id(2)]: change("Two", SUNDAY) }));
    await waitFor(() => expect(said("Best")).toContain("All set"));
    expect(said("Best")).not.toContain("%");
  });

  it("says what an old ESPN read needs, in one short line", async () => {
    const old: League = {
      site: "espn",
      name: "Old",
      listed: { readAt: "2026-12-14T12:00:00Z" },
      lineup: () => [409],
      waivers: () => [409],
    };
    visit(server({ [espnId(1)]: old, [id(2)]: change("Two", SUNDAY) }));
    await waitFor(() => expect(said("Old")).toContain("This is last week's read."));
    expect(said("Old")).toContain("10 days old");
  });

  const live = (more: object) => ({
    asOf: "2026-12-24T17:22:00Z",
    ended: false,
    known: true,
    left: 3,
    opponentLeft: 2,
    opponentPoints: 18.5,
    points: 38.9,
    rough: false,
    unscored: false,
    ...more,
  });
  const playing = (site: League["site"], more: object, over: Partial<LineupOut> = {}): League => ({
    site,
    name: "Game",
    lineup: () => [200, lineup("Game", null, { live: live(more), ...over })],
  });
  const STALE = /scores from \w{3} \d+:22 [AP]M/;

  it.each([
    ["games began since the read", { unscored: true }],
    ["games ended since the read", { ended: true }],
  ])("says when an ESPN card's scores are from once %s", async (_when, more) => {
    visit(server({ [espnId(1)]: playing("espn", more), [id(2)]: change("Two", SUNDAY) }));
    await waitFor(() => expect(said("Game")).toMatch(STALE));
    expect(said("Game")).not.toContain("Live");
    screen.getByText(STALE, { exact: false });
  });

  it("says older scores when the read has no time", async () => {
    const at = playing("espn", { unscored: true, asOf: null });
    visit(server({ [espnId(1)]: at, [id(2)]: change("Two", SUNDAY) }));
    await waitFor(() => expect(said("Game")).toContain("ESPN · older scores"));
  });

  it("says it once, not the read's age too, when the read is over a day old", async () => {
    const at = {
      ...playing("espn", { unscored: true }),
      listed: { readAt: "2026-12-22T12:00:00Z" },
    };
    visit(server({ [espnId(1)]: at, [id(2)]: change("Two", SUNDAY) }));
    await waitFor(() => expect(said("Game")).toMatch(STALE));
    expect(said("Game")).not.toContain("days old");
  });

  it.each([
    ["live", "espn", {}, {}, "Live"],
    ["before kickoff", "espn", { known: false }, {}, ""],
    ["a two-week matchup", "sleeper", { left: 0, opponentLeft: 0 }, { noOdds: "Two weeks." }, ""],
    ["a Sleeper league", "sleeper", {}, {}, "Live"],
  ] as const)("says no age of the scores: %s", async (_what, site, more, over, word) => {
    const n = site === "espn" ? espnId(1) : id(1);
    visit(server({ [n]: playing(site, more, over), [id(2)]: change("Two", SUNDAY) }));
    await waitFor(() => expect(sum()).toMatch(/need|set|Nothing/));
    expect(said("Game")).toContain(word);
    expect(said("Game")).not.toMatch(/scores/);
  });

  it("says no age of the scores once a guillotine week is settled", async () => {
    const team = {
      chance: 1,
      holes: 0,
      left: 0,
      name: "A",
      points: 90,
      projected: 90,
      rosterId: 1,
    };
    const survive = { teams: [team, { ...team, rosterId: 2 }], teamsLeft: 2 };
    const over = { survive } as unknown as Partial<LineupOut>;
    const at = playing("espn", { ended: true }, over);
    visit(server({ [espnId(1)]: at, [id(2)]: change("Two", SUNDAY) }));
    await waitFor(() => expect(said("Game")).toContain("38.9"));
    expect(said("Game")).not.toMatch(/scores/);
  });

  it("waits a minute when there were too many tries, then goes on by itself", async () => {
    vi.useFakeTimers();
    let full = true;
    const at = server({
      [id(1)]: { ...change("One", SUNDAY), waivers: () => (full ? [429] : [200, waivers()]) },
      [id(2)]: change("Two", SUNDAY),
    });
    visit(at);
    await vi.advanceTimersByTimeAsync(100);
    expect(said("One")).toContain("Checking this league again in a minute.");
    expect(at.weeks()).toBe(2); // the second league waits too
    full = false;
    await vi.advanceTimersByTimeAsync(BUSY_MS);
    expect(said("One")).toContain("Start One Starter");
    expect(sum()).toBe("Both leagues need something");
  });

  it("asks once more when the rain wasn't in yet, as the league's own page does", async () => {
    vi.useFakeTimers();
    let asked = 0;
    const wet: League = {
      site: "sleeper",
      name: "Wet",
      lineup: () => [
        200,
        ++asked === 1 ? lineup("Wet", null, { rainPending: true }) : lineup("Wet", SUNDAY),
      ],
    };
    visit(server({ [id(1)]: wet, [id(2)]: { site: "sleeper", name: "Dry" } }));
    await vi.advanceTimersByTimeAsync(100);
    expect(sum()).toBe("All set in every league");
    await vi.advanceTimersByTimeAsync(RAIN_RETRY_MS);
    expect(said("Wet")).toContain("Start Wet Starter");
    await vi.advanceTimersByTimeAsync(RAIN_RETRY_MS * 3);
    expect(asked).toBe(2);
  });

  it("reads ten leagues by itself and the others on a tap", async () => {
    const many = Object.fromEntries(
      Array.from({ length: MAX_READ + 2 }, (_, i) => [id(i), change(`League ${i}`, SUNDAY)]),
    );
    const at = server(many);
    visit(at);
    await waitFor(() => expect(sum()).toBe("10 of 10 leagues need something"));
    expect(at.weeks()).toBe(MAX_READ * 2);
    fireEvent.click(screen.getAllByRole("button", { name: "Check this league" })[0] as HTMLElement);
    await waitFor(() => expect(sum()).toBe("11 of 11 leagues need something"));
  });

  it("keeps answers for 5 minutes, and stops reading when the page is left", async () => {
    let now = NOW;
    const at = server(
      Object.fromEntries([1, 2, 3].map((n) => [id(n), change(`League ${n}`, SUNDAY)])),
    );
    visit(at, true, () => now);
    await waitFor(() => expect(sum()).toBe("All 3 leagues need something"));
    cleanup();
    now += KEEP_MS - 1000;
    visit(at, true, () => now);
    await new Promise((done) => setTimeout(done, 50));
    expect(sum()).toBe("All 3 leagues need something");
    expect(at.weeks()).toBe(6);
    cleanup();
    now += 1000;
    visit(at, true, () => now);
    await waitFor(() => expect(at.weeks()).toBeGreaterThan(6));
    cleanup();
    await new Promise((done) => setTimeout(done, 50));
    expect(at.weeks()).toBeLessThan(12);
  });

  it("isn't there for someone in one league", async () => {
    // This server answers 404 to what only This week's side cards ask for (#2952).
    vi.useFakeTimers();
    const at = server({ [id(80)]: change("Only", SUNDAY) });
    const store = visit(at, false);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(screen.getByRole("heading", { name: "Do now, week 16" })).toBeTruthy();
    expect(hasSeveral(store)).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    expect(screen.queryByText("All your leagues")).toBeNull();
  });

  it("is the first way to switch from two leagues on", async () => {
    await loadLeagueSheet(); // its script loads in real time, which the fake clock doesn't wait for
    vi.useFakeTimers();
    const at = server({ [id(80)]: change("One", SUNDAY), [id(2)]: change("Two", SUNDAY) });
    visit(at, false);
    await vi.advanceTimersByTimeAsync(10_000);
    await vi.dynamicImportSettled(); // the list's own script, on its way since the page opened
    // Found out in the middle of a visit: the line would push the tabs down (#1689).
    const line = { name: "Back to All leagues" };
    expect(screen.queryByRole("button", line)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Waivers" }));
    expect(screen.queryByRole("button", line)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    // The menu's choice and the page behind it are loaded when asked for.
    const all = await vi.waitFor(() => screen.getByRole("button", { name: /All your leagues/ }));
    fireEvent.click(all);
    await vi.waitFor(() => expect(names()).toEqual(["One", "Two"]));
    expect(screen.getByRole("heading", { level: 1, name: "Your leagues" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "One" }));
    await vi.waitFor(() => screen.getByRole("button", line));
  });
});

describe("what is known of the leagues", () => {
  const league = (name: string, more: Partial<MyLeague> = {}): MyLeague => ({
    platform: "sleeper",
    leagueId: name,
    name,
    teams: null,
    username: "me",
    undrafted: false,
    draftAt: null,
    over: false,
    readAt: null,
    ...more,
  });

  it("keeps the given order between leagues that are level", () => {
    const list = ["a", "b", "c"].map((name) => league(name));
    expect(inOrder(list, () => null)).toEqual(list);
    const draft = league("d", { undrafted: true, draftAt: 5 });
    const undated = league("e", { undrafted: true });
    const order = inOrder([undated, draft, ...list], () => null).map((l) => l.name);
    expect(order).toEqual(["a", "b", "c", "d", "e"]);
  });

  it("tells a busy server, an old read, a finished season and a wrong key apart", () => {
    const good = { kind: "ok", lineup: lineup("A", null) } as const;
    const kind = (week: LeagueWeek): string => week.kind;
    expect(kind(weekFrom(good, { kind: "problem", message: TOO_MANY }))).toBe("busy");
    expect(
      kind(weekFrom({ kind: "stale", message: ESPN_REOPEN }, { kind: "problem", message: "" })),
    ).toBe("quiet");
    expect(
      kind(weekFrom({ kind: "stale", message: "x", over: true }, { kind: "problem", message: "" })),
    ).toBe("over");
    expect(kind(weekFrom(good, { kind: "needs-key", wrongKey: true }))).toBe("needs-key");
    // A league joined without a team: nothing failed, so nothing says "Try again".
    const none = { kind: "problem", message: SLEEPER_404 } as const;
    expect(weekFrom(none, none)).toEqual({ kind: "quiet", message: NO_TEAM });
  });

  it("counts the leagues for a week, and never from a list in part", () => {
    const store = new Store();
    const mine = { leagues: [league("a"), league("b")], failed: [], needsKey: null };
    expect(countIsOld(store, NOW)).toBe(true);
    rememberCount(store, { ...mine, failed: ["espn"] }, NOW);
    expect(hasSeveral(store)).toBe(false);
    rememberCount(store, mine, NOW);
    expect(hasSeveral(store)).toBe(true);
    expect(countIsOld(store, NOW + 6 * 86_400_000)).toBe(false);
    expect(countIsOld(store, NOW + 8 * 86_400_000)).toBe(true);
    rememberCount(store, { ...mine, leagues: [league("a"), league("b", { over: true })] }, NOW);
    expect(hasSeveral(store)).toBe(false);
    store.setItem(COUNT_KEY, "{broken");
    expect(hasSeveral(store)).toBe(false);
  });
});

describe("team pictures on Your leagues (#1454)", () => {
  it("draws no picture of the chosen league on another league's knocked-out team", async () => {
    const at = server({
      [id(1)]: {
        site: "sleeper",
        name: "Last One Standing",
        lineup: () => [200, lineup("Mine", null, { teamId: "1", knockedOut: { week: 9 } })],
      },
    });
    const asked: string[] = [];
    const fetch = (url: string) => {
      if (!url.endsWith("/pictures")) return at.fetch(url);
      asked.push(url);
      return Promise.resolve({
        status: 200,
        json: () => Promise.resolve({ pictures: { "1": "abc" } }),
      });
    };
    visit({ ...at, fetch });
    await waitFor(() => expect(said("Last One Standing")).toContain("Out in week 9"));
    await waitFor(() => expect(asked).toHaveLength(1));
    await new Promise((done) => setTimeout(done, 20));
    expect(document.querySelector(".ola-match .ots-team")).not.toBeNull();
    expect(document.querySelector(".ola-match img")).toBeNull();
  });
});

describe("a tapped alert about several leagues", () => {
  it("opens Your leagues and reads them again", async () => {
    const at = server({ [id(1)]: { site: "sleeper", name: "Office" } });
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
    saveChoice(store, { leagueId: id(80), username: "me", name: "Chosen" });
    let tap: (hash: string) => void = () => undefined;
    const links = (open: (hash: string) => void) => {
      tap = open;
      return () => undefined;
    };
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={at.fetch}
        now={() => NOW}
        links={links}
      />,
    );
    await waitFor(() => expect(names()).toEqual(["Office"]));
    const before = at.weeks();
    tap("#leagues");
    await waitFor(() => expect(at.weeks()).toBeGreaterThan(before));
    expect(loadChoice(store)?.leagueId).toBe(id(80)); // nothing was picked for them
  });
});

describe("where the cards stand on a later visit (#1644)", () => {
  const three = (): Readonly<Record<string, League>> => ({
    [id(1)]: { site: "sleeper", name: "Calm" },
    [id(2)]: change("Sunday", SUNDAY),
    [espnId(3)]: { ...change("Friday", FRIDAY), site: "espn" },
  });
  const KEYS = [`espn:${espnId(3)}`, `sleeper:${id(2)}`, `sleeper:${id(1)}`];
  const WIDE = globalThis.innerWidth;
  const kept = (playing: unknown) => JSON.stringify({ playing });
  const lastTime = (tall: Record<string, number> = {}, wide = WIDE) =>
    kept({ keys: KEYS, wide, tall });

  /** A visit that finds `saved` on the device. With `weeks` false no league's week ever answers. */
  function again(saved: string | null, weeks = true, leagues = three()): Store {
    const at = server(leagues);
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    saveChoice(store, { leagueId: id(80), username: "me", name: "Chosen" });
    store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
    if (saved !== null) store.setItem(ORDER_KEY, saved);
    const fetch = (url: string) =>
      !weeks && /\/(lineup|waivers)/.test(url)
        ? new Promise<never>(() => undefined)
        : at.fetch(url);
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => NOW} />);
    return store;
  }
  const held = (name: string): string =>
    cards().find((c) => c.querySelector("h2")?.textContent === name)?.style.height ?? "";

  afterEach(() => vi.restoreAllMocks());

  it("lists them as the sites do on a first visit, and keeps where they ended up", async () => {
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(188);
    const store = again(null);
    await waitFor(() => expect(names()).toEqual(["Friday", "Sunday", "Calm"]));
    await waitFor(() => expect(readOrder(store, "playing")?.keys).toEqual(KEYS));
    const order = readOrder(store, "playing");
    expect(order?.wide).toBe(WIDE);
    expect(order?.tall).toEqual(Object.fromEntries(KEYS.map((key) => [key, 188])));
  });

  it("draws them where they ended up last time before any week is in", async () => {
    again(lastTime(), false);
    await waitFor(() => expect(cards()).toHaveLength(3));
    expect(names()).toEqual(["Friday", "Sunday", "Calm"]);
    expect(sum()).toContain("Checking");
  });

  it("without a note they wait in the sites' order", async () => {
    again(null, false);
    await waitFor(() => expect(cards()).toHaveLength(3));
    expect(names()).toEqual(["Calm", "Sunday", "Friday"]);
  });

  it("holds a waiting card at the height it had, in a window of the same width only", async () => {
    again(lastTime({ [KEYS[2] as string]: 96, [KEYS[0] as string]: 188 }), false);
    await waitFor(() => expect(cards()).toHaveLength(3));
    expect([held("Friday"), held("Sunday"), held("Calm")]).toEqual(["188px", "", "96px"]);
    cleanup();
    again(lastTime({ [KEYS[0] as string]: 188 }, WIDE + 300), false);
    await waitFor(() => expect(cards()).toHaveLength(3));
    expect(held("Friday")).toBe("");
  });

  it("lets a card be as tall as its week once that is in", async () => {
    again(lastTime({ [KEYS[0] as string]: 400, [KEYS[2] as string]: 400 }));
    await waitFor(() => expect(said("Calm")).toContain("All set"));
    await waitFor(() => expect(said("Friday")).toContain("Friday Starter"));
    expect([held("Friday"), held("Calm")]).toEqual(["", ""]);
  });

  it("moves them once more when the week has changed since", async () => {
    const before = [...KEYS].reverse();
    const store = again(kept({ keys: before, wide: WIDE, tall: {} }));
    await waitFor(() => expect(names()).toEqual(["Friday", "Sunday", "Calm"]));
    await waitFor(() => expect(readOrder(store, "playing")?.keys).toEqual(KEYS));
  });

  it("puts a league it did not know last, and forgets one that is gone", async () => {
    const note = kept({ keys: [`sleeper:${id(9)}`, KEYS[0]], wide: WIDE, tall: {} });
    again(note, false);
    await waitFor(() => expect(cards()).toHaveLength(3));
    expect(names()).toEqual(["Friday", "Calm", "Sunday"]);
  });

  it("leaves the cards under a finger where they are, and still notes the order", async () => {
    let answer: (reply: unknown) => void = () => undefined;
    const at = server(three());
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    saveChoice(store, { leagueId: id(80), username: "me", name: "Chosen" });
    store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
    // The last league's lineup waits until the person has touched the page.
    const fetch = (url: string) =>
      url.includes(`${espnId(3)}/lineup`)
        ? new Promise((done) => (answer = done)).then(() => at.fetch(url))
        : at.fetch(url);
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => NOW} />);
    await waitFor(() => expect(said("Sunday")).toContain("Sunday Starter"));
    fireEvent.pointerDown(globalThis.window);
    answer(null);
    await waitFor(() => expect(readOrder(store, "playing")?.keys).toEqual(KEYS));
    expect(names()).toEqual(["Calm", "Sunday", "Friday"]);
  });

  it.each([
    ["not JSON", "{"],
    ["a list", "[1]"],
    ["no keys", kept({ wide: WIDE, tall: {} })],
    ["keys that are not text", kept({ keys: [1, 2], wide: WIDE, tall: {} })],
    ["no width", kept({ keys: KEYS, tall: {} })],
    ["no heights", kept({ keys: KEYS, wide: WIDE, tall: null })],
  ])("reads a damaged note (%s) as none", (_, saved) => {
    const store = new Store();
    store.setItem(ORDER_KEY, saved);
    expect(readOrder(store, "playing")).toBeNull();
  });

  it("drops heights that are not sizes, and keeps the two lists apart", () => {
    const store = new Store();
    const playing = { keys: KEYS, wide: WIDE, tall: { a: 120, b: "tall", c: 0, d: -4 } };
    const finished = { keys: ["sleeper:1"], wide: 390, tall: {} };
    store.setItem(ORDER_KEY, JSON.stringify({ playing, finished }));
    expect(readOrder(store, "playing")?.tall).toEqual({ a: 120 });
    expect(readOrder(store, "finished")?.keys).toEqual(["sleeper:1"]);
    expect(keptHeight(readOrder(store, "playing"), "a", WIDE)).toBe(120);
    expect(keptHeight(readOrder(store, "playing"), "a", WIDE + 1)).toBeNull();
    expect(keptHeight(readOrder(store, "playing"), "zz", WIDE)).toBeNull();
    expect(keptHeight(null, "a", WIDE)).toBeNull();
  });

  it("works where nothing can be kept", async () => {
    const at = server(three());
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    saveChoice(store, { leagueId: id(80), username: "me", name: "Chosen" });
    store.setItem(COUNT_KEY, JSON.stringify({ n: 3, at: NOW }));
    const plain = store.setItem;
    store.setItem = (key: string, value: string): void => {
      if (key === ORDER_KEY) throw new Error("blocked");
      plain(key, value);
    };
    render(
      <LeagueApp serverUrl="https://x.test" storage={store} fetch={at.fetch} now={() => NOW} />,
    );
    await waitFor(() => expect(names()).toEqual(["Friday", "Sunday", "Calm"]));
    expect(store.getItem(ORDER_KEY)).toBeNull();
  });
});

describe("last week's line", () => {
  it("never holds up another league's card", async () => {
    const at = server({ [id(1)]: change("One", SUNDAY), [id(2)]: change("Two", SUNDAY) });
    const plain = at.fetch;
    // The news of the week before never comes.
    visit({
      ...at,
      fetch: (url: string) =>
        url.includes("/last-week") ? new Promise<never>(() => undefined) : plain(url),
    });
    await waitFor(() => expect(said("Two")).toContain("Two Starter"));
    expect(said("One")).toContain("One Starter");
  });
});

describe("a week with no last week to tell of", () => {
  /** A Tuesday, when a card holds a place for the line while it is read. */
  const TUESDAY = Date.parse("2026-12-29T19:20:00Z");
  const two = () => server({ [id(1)]: change("One", SUNDAY), [id(2)]: change("Two", SUNDAY) });
  const held = () => document.querySelectorAll(".ola-news[data-wait]").length;

  it("holds no place for it on the next visit, so the card doesn't grow and shrink", async () => {
    forgetLastWeek();
    const first = visit(two(), true, () => TUESDAY);
    await waitFor(() =>
      expect(JSON.parse(first.getItem(ORDER_KEY) ?? "null")?.playing.bare).toHaveLength(2),
    );
    cleanup();
    forgetWeeks();
    forgetLastWeek();
    const at = two();
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={first}
        // Still being asked: the moment the place would be held.
        fetch={(url: string) =>
          url.includes("/last-week") ? new Promise<never>(() => undefined) : at.fetch(url)
        }
        now={() => TUESDAY}
      />,
    );
    await waitFor(() => expect(said("Two")).toContain("Two Starter"));
    expect(held()).toBe(0);
    // Nothing forgets it while the answer is on its way.
    expect(JSON.parse(first.getItem(ORDER_KEY) ?? "null").playing.bare).toHaveLength(2);
  });

  it("holds the place on a first visit, when nothing is noted", async () => {
    forgetLastWeek();
    const at = two();
    visit(
      {
        ...at,
        fetch: (url: string) =>
          url.includes("/last-week") ? new Promise<never>(() => undefined) : at.fetch(url),
      },
      true,
      () => TUESDAY,
    );
    await waitFor(() => expect(held()).toBeGreaterThan(0));
  });
});

describe("when a second league is connected", () => {
  const DAY = 86_400_000;
  const two = () =>
    server({ [id(1)]: { site: "sleeper", name: "Office" }, [id(2)]: change("Sunday", SUNDAY) });

  /** A signed-in visit with nothing chosen yet, or with what `before` saved. */
  function arrive(
    at: ReturnType<typeof server>,
    before: (store: Store) => void = () => undefined,
  ): Store {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    before(store);
    render(
      <LeagueApp serverUrl="https://x.test" storage={store} fetch={at.fetch} now={() => NOW} />,
    );
    return store;
  }

  const counted = (n: number, age: number) => (store: Store) =>
    store.setItem(COUNT_KEY, JSON.stringify({ n, at: NOW - age }));
  const chosen = (store: Store): void =>
    saveChoice(store, { leagueId: id(1), username: "me", name: "Office" });
  const lists = (at: ReturnType<typeof server>): number =>
    at.urls.filter((url) => url.endsWith("/api/v1/espn/leagues")).length;
  const allLink = () => screen.queryByRole("button", { name: /All leagues/ });
  const yourLeagues = () => screen.queryByRole("heading", { level: 1, name: "Your leagues" });

  async function search(): Promise<void> {
    fireEvent.input(await screen.findByLabelText("Your Sleeper username"), {
      target: { value: "me" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
  }

  it("opens Your leagues for a first connection that finds two, with the link from then on", async () => {
    const at = two();
    const store = arrive(at);
    await search();
    await waitFor(() => expect(names()).toEqual(["Sunday", "Office"]));
    expect(yourLeagues()).toBeTruthy();
    expect(hasSeveral(store)).toBe(true);
    expect(loadChoice(store)).toBeNull(); // nothing was picked for them
    fireEvent.click(screen.getByRole("button", { name: "Office" }));
    await waitFor(() => expect(allLink()).toBeTruthy());
    expect(loadChoice(store)?.leagueId).toBe(id(1));
  });

  it("opens the only league as before, with no link", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const at = server({ [id(1)]: { site: "sleeper", name: "Office" } });
    const store = arrive(at);
    await search();
    await vi.waitFor(() => expect(loadChoice(store)?.leagueId).toBe(id(1)));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(yourLeagues()).toBeNull();
    expect(allLink()).toBeNull();
    expect(hasSeveral(store)).toBe(false);
  });

  it("counts an ESPN league that was read later in the week", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const at = server({
      [id(1)]: { site: "sleeper", name: "Office" },
      [espnId(2)]: { site: "espn", name: "Neighbors" },
    });
    arrive(at, (store) => {
      chosen(store);
      counted(1, DAY)(store);
    });
    expect(allLink()).toBeNull();
    await vi.advanceTimersByTimeAsync(5000);
    // The line above the tabs waits for the next visit; "Switch league" has the way at once.
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    await vi.waitFor(() => screen.getByRole("button", { name: /All your leagues/ }));
    expect(allLink()).toBeNull();
  });

  it.each([
    [0, 1],
    [3, 0],
  ])("a count of %i from yesterday is asked again %i times", async (n, asked) => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const at = two();
    arrive(at, (store) => {
      chosen(store);
      counted(n, DAY)(store);
    });
    // Only the page itself may ask: a count of three opens on Your leagues, which lists.
    const before = n > 1 ? 1 : 0;
    await vi.advanceTimersByTimeAsync(60_000);
    await vi.waitFor(() => expect(lists(at)).toBe(before + asked));
  });

  it("asks nothing while there is no league to show", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const at = two();
    arrive(at);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(at.urls.filter((url) => url.includes("/users/"))).toEqual([]);
  });

  it("raises the count from a list that came back, and only a full count lowers it", () => {
    const store = new Store();
    sawList(store, "sleeper", 1, NOW);
    expect(hasSeveral(store)).toBe(false);
    sawList(store, "espn", 1, NOW);
    expect(hasSeveral(store)).toBe(true);
    sawList(store, "espn", 0, NOW);
    expect(hasSeveral(store)).toBe(true);
    expect(countIsOld(store, NOW)).toBe(false);
    countAgain(store);
    expect(countIsOld(store, NOW)).toBe(true);
    expect(hasSeveral(store)).toBe(true); // the link stays while it is counted again
    rememberCount(store, { leagues: [], failed: [], needsKey: null }, NOW);
    expect(hasSeveral(store)).toBe(false);
  });

  it("lists under the chosen league's name, else the one searched for", () => {
    const store = new Store();
    expect(myUsername(store)).toBeNull();
    store.setItem("ontheclock.league.sleeperUser", "not a name!");
    expect(myUsername(store)).toBeNull();
    store.setItem("ontheclock.league.sleeperUser", "typed");
    expect(myUsername(store)).toBe("typed");
    chosen(store);
    expect(myUsername(store)).toBe("me");
  });
});

describe("the number on the app's icon (issue #2041)", () => {
  afterEach(() => Reflect.deleteProperty(navigator, "setAppBadge"));

  it("adds up the jobs of every league", async () => {
    const set = vi.fn((_n: number) => Promise.resolve());
    Object.defineProperty(navigator, "setAppBadge", { value: set, configurable: true });
    visit(
      server({
        [id(1)]: change("One", "2026-12-27T18:00:00Z"),
        [id(2)]: change("Two", "2026-12-27T18:00:00Z"),
      }),
    );
    await waitFor(() => expect(set).toHaveBeenLastCalledWith(2));
  });
});
