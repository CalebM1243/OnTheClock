import { openTab } from "./more-tabs";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { PicturesFrom } from "../src/league/pics";
import { Transactions, points, sideText } from "../src/league/Transactions";
import { loadTransactions, looksLikeCard, saveChoice, type LeagueFetch } from "../src/league/load";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";

const CARD: TransactionCard = {
  whatif: null,
  weeksGraded: 9,
  teamNames: {},
  readAt: null,
  luck: null,
  regret: null,
  profiles: [
    {
      team: 3,
      trades: 1,
      tradeNet: 28,
      pickups: 2,
      pickupHits: 1,
      hitRate: 0.5,
      dropRegret: { player: "Dropped Dan", points: 41.2 },
      lineupEfficiency: 0.93,
      benchPoints: 55.4,
      weeks: 9,
      badges: ["trade_shark", "mystery_code"],
    },
    {
      team: 5,
      trades: 0,
      tradeNet: 0,
      pickups: 0,
      pickupHits: 0,
      hitRate: null,
      dropRegret: null,
      lineupEfficiency: null,
      benchPoints: 0,
      weeks: 0,
      badges: [],
    },
  ],
  teams: [
    { team: 3, trades: 28, waivers: 4.5, total: 32.5, moves: 3 },
    { team: 5, trades: -18, waivers: 0, total: -18, moves: 1 },
  ],
  moves: [
    {
      kind: "trade",
      week: 4,
      winner: 3,
      swing: 46,
      sides: [
        {
          team: 3,
          gets: ["Star Back"],
          gives: ["Bad One", "Bad Two", "Bad Three"],
          gain: 28,
          weeks: 8,
          firstWeek: 4,
          getsPlayers: [],
          givesPlayers: [],
          trail: [5, 12],
          trailWeeks: [4, 5],
        },
        {
          team: 5,
          gets: ["Bad One", "Bad Two", "Bad Three"],
          gives: ["Star Back"],
          gain: -18,
          weeks: 8,
          firstWeek: 4,
          getsPlayers: [],
          givesPlayers: [],
          trail: [5, 12],
          trailWeeks: [4, 5],
        },
      ],
    },
    {
      kind: "waiver",
      week: 6,
      winner: null,
      swing: 12.5,
      sides: [
        {
          team: 3,
          gets: ["Cal Pickup"],
          gives: [],
          gain: 12.5,
          weeks: 6,
          firstWeek: 4,
          getsPlayers: [],
          givesPlayers: [],
          trail: [5, 12],
          trailWeeks: [4, 5],
        },
      ],
    },
  ],
};

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

describe("transactions", () => {
  it("asks the right route for each platform, with the key", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url, init) => {
      urls.push(`${url} ${init.headers.Authorization}`);
      return Promise.resolve(answer(200, CARD));
    };
    const base = "https://example.test";
    expect((await loadTransactions(fetch, base, TOKEN, "sleeper", LEAGUE)).kind).toBe("ok");
    expect((await loadTransactions(fetch, base, TOKEN, "espn", "555")).kind).toBe("ok");
    expect(urls).toEqual([
      `${base}/api/v1/sleeper/leagues/${LEAGUE}/transactions Bearer ${TOKEN}`,
      `${base}/api/v1/espn/leagues/555/transactions Bearer ${TOKEN}`,
    ]);
  });

  it("explains each way it can fail", async () => {
    const base = "https://example.test";
    const give =
      (status: number, body: unknown = {}): LeagueFetch =>
      () =>
        Promise.resolve(answer(status, body));
    const read = (status: number, body?: unknown) =>
      loadTransactions(give(status, body), base, TOKEN, "sleeper", LEAGUE);
    expect(await read(401)).toMatchObject({ kind: "needs-key" });
    expect(await read(409)).toMatchObject({ kind: "problem", message: /played yet/ });
    expect(await read(404)).toMatchObject({ kind: "problem" });
    const espn404 = await loadTransactions(give(404), base, TOKEN, "espn", "555");
    expect(espn404).toMatchObject({ kind: "problem" });
    expect((espn404 as { message: string }).message).toContain("Open your league on ESPN");
    expect((espn404 as { message: string }).message).not.toContain("npm");
    expect(await read(200, { moves: 1 })).toMatchObject({ kind: "problem" });
    const offline: LeagueFetch = () => Promise.reject(new Error("offline"));
    expect(await loadTransactions(offline, base, TOKEN, "sleeper", LEAGUE)).toMatchObject({
      kind: "problem",
    });
    expect(looksLikeCard(CARD)).toBe(true);
    expect(looksLikeCard(null)).toBe(false);
  });

  it("shows the trade, the pickups and the totals", async () => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, CARD));
    render(
      <Transactions
        serverUrl="https://example.test"
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        onKey={() => undefined}
      />,
    );
    expect(await screen.findByText(/Team 3 won by [\d.]+ pts/)).toBeTruthy();
    expect(screen.getAllByText("+28.0 pts").length).toBeGreaterThan(0);
    expect(screen.getAllByText("-18.0 pts").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Star Back").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Cal Pickup").length).toBeGreaterThan(0);
    expect(screen.getAllByText("+32.5").length).toBeGreaterThan(0);
    expect(screen.getByText("League leaderboard")).toBeTruthy();
    expect(screen.getByText("Best trader")).toBeTruthy();
    expect(screen.getByText(/Ranked by points above replacement/)).toBeTruthy();
    expect(screen.getAllByRole("list", { name: /Net starting/ }).length).toBe(1);
  });

  const show = (card: TransactionCard) => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, card));
    render(
      <Transactions
        serverUrl="https://example.test"
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        onKey={() => undefined}
      />,
    );
  };

  it("does not list a move that only dropped a player as a pickup", async () => {
    const [, pickup] = CARD.moves;
    const [mine] = pickup!.sides;
    show({ ...CARD, moves: [{ ...pickup!, sides: [{ ...mine!, gets: [], gives: ["Dan"] }] }] });
    expect(await screen.findByText("Nothing to grade yet")).toBeTruthy();
    expect(screen.queryByText("A pickup")).toBeNull();
    expect(screen.queryByText("Best pickup")).toBeNull();
  });

  it("says picks and waiver money changed hands and names no winner", async () => {
    const [trade] = CARD.moves;
    const [mine, theirs] = trade!.sides;
    const sides = [mine!, { ...theirs!, gets: [] }];
    for (const [extra, note, nothing] of [
      [{ picks: 2 }, "Also traded, but not in the points: 2 draft picks.", "Draft picks"],
      [{ picks: 1 }, "Also traded, but not in the points: 1 draft pick.", "Draft picks"],
      [{ money: true }, "Also traded, but not in the points: waiver money.", "Waiver money"],
      [
        { picks: 2, money: true },
        "Also traded, but not in the points: 2 draft picks and waiver money.",
        "Draft picks and waiver money",
      ],
    ] as const) {
      show({ ...CARD, moves: [{ ...trade!, ...extra, sides }] });
      expect(await screen.findByText(note)).toBeTruthy();
      expect(screen.getByText(nothing)).toBeTruthy();
      expect(screen.queryByText("Nothing")).toBeNull();
      expect(screen.queryByText(/won by|Even trade|Team 3 won/)).toBeNull();
      cleanup();
    }
  });

  it("says how many trades have no grade", async () => {
    for (const [ungradedTrades, text] of [
      [
        1,
        "1 more trade was for draft picks or waiver money only, or between three or more teams, so it has no grade.",
      ],
      [
        2,
        "2 more trades were for draft picks or waiver money only, or between three or more teams, so they have no grade.",
      ],
    ] as const) {
      show({ ...CARD, ungradedTrades });
      expect(await screen.findByText(text)).toBeTruthy();
      cleanup();
    }
  });

  it("says '1 played week' after one week and '2 played weeks' after two", async () => {
    for (const [weeksGraded, text] of [
      [1, /Graded on 1 played week\./],
      [2, /Graded on 2 played weeks\./],
    ] as const) {
      const fetch: LeagueFetch = () => Promise.resolve(answer(200, { ...CARD, weeksGraded }));
      render(
        <Transactions
          serverUrl="https://example.test"
          fetch={fetch}
          token={TOKEN}
          platform="sleeper"
          leagueId={LEAGUE}
          onKey={() => undefined}
        />,
      );
      expect(await screen.findByText(text)).toBeTruthy();
      cleanup();
    }
  });

  it("shows a picture when there is one and letters when it fails", async () => {
    const photo = "https://sleepercdn.com/content/nfl/players/thumb/1.jpg";
    const withPhoto: TransactionCard = {
      ...CARD,
      moves: CARD.moves.map((m) => ({
        ...m,
        sides: m.sides.map((s) => ({
          ...s,
          getsPlayers: s.gets.map((name) => ({ playerId: "1", name, position: "WR", team: "KC" })),
        })),
      })),
    };
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, withPhoto));
    const { container } = render(
      <PicturesFrom platform="sleeper">
        <Transactions
          serverUrl="https://example.test"
          fetch={fetch}
          token={TOKEN}
          platform="sleeper"
          leagueId={LEAGUE}
          onKey={() => undefined}
        />
      </PicturesFrom>,
    );
    await screen.findByText(/Team 3 won by [\d.]+ pts/);
    const img = container.querySelector(`img[src="${photo}"]`) as HTMLImageElement;
    expect(img.getAttribute("alt")).toBe("");
    fireEvent.error(img);
    await waitFor(() => expect(container.contains(img)).toBe(false));
  });

  it("shows the teams' own names, and Team N for one without a name", async () => {
    const named = { ...CARD, teamNames: { "3": "Little Lambs" } };
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, named));
    render(
      <Transactions
        serverUrl="https://example.test"
        fetch={fetch}
        token={TOKEN}
        platform="espn"
        leagueId={LEAGUE}
        onKey={() => undefined}
      />,
    );
    expect(await screen.findByText(/Little Lambs won by/)).toBeTruthy();
    expect(screen.getAllByText("Little Lambs").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Team 5").length).toBeGreaterThan(0);
  });

  it("reads the Managers page from the card", async () => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, CARD));
    render(
      <Transactions
        serverUrl="https://example.test"
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        onKey={() => undefined}
        as="managers"
      />,
    );
    expect(await screen.findByRole("heading", { name: "Every manager" })).toBeTruthy();
    expect(screen.getByText("Trade shark")).toBeTruthy();
    expect(screen.queryByText("mystery_code")).toBeNull();
  });

  it("marks your own team, but not in the recap's text for a group chat", async () => {
    const team = CARD.profiles[0]!.team;
    const own = `Team ${team} (you)`;
    const card = { ...CARD, teamNames: {}, mine: team };
    const show = (as: "managers" | "recap"): void => {
      cleanup();
      render(
        <Transactions
          serverUrl="https://example.test"
          fetch={() => Promise.resolve(answer(200, card))}
          token={TOKEN}
          platform="sleeper"
          leagueId={LEAGUE}
          onKey={() => undefined}
          as={as}
        />,
      );
    };
    show("managers");
    expect((await screen.findAllByText(own)).length).toBeGreaterThan(0);
    show("recap");
    await screen.findByRole("button", { name: /Copy as text/ });
    expect(screen.queryByText(own)).toBeNull();
  });

  it("says so when a card has no profiles", async () => {
    const old = { ...CARD, profiles: undefined };
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, old));
    render(
      <Transactions
        serverUrl="https://example.test"
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        onKey={() => undefined}
        as="managers"
      />,
    );
    expect(await screen.findByText(/No manager profiles yet/)).toBeTruthy();
  });

  it("words one side and signs points", () => {
    expect(
      sideText(
        {
          team: 2,
          gets: [],
          gives: ["A"],
          gain: 0,
          weeks: 0,
          firstWeek: 4,
          getsPlayers: [],
          givesPlayers: [],
          trail: [5, 12],
          trailWeeks: [4, 5],
        },
        { "2": "Rams" },
      ),
    ).toBe("Rams got nothing for A");
    expect(
      sideText({
        team: 2,
        gets: [],
        gives: ["A"],
        gain: 0,
        weeks: 0,
        firstWeek: 4,
        getsPlayers: [],
        givesPlayers: [],
        trail: [5, 12],
        trailWeeks: [4, 5],
      }),
    ).toBe("Team 2 got nothing for A");
    expect(points(3)).toBe("+3.0");
    expect(points(-3)).toBe("-3.0");
    expect(points(0)).toBe("0.0");
  });

  it("is a tab of the league page, using the league picked on the waivers tab", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone", name: "Some league" });
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve(url.endsWith("/activity") ? answer(404, {}) : answer(200, CARD));
    };
    render(
      <LeagueApp serverUrl="https://example.test" storage={store} fetch={fetch} now={() => 0} />,
    );
    await openTab("Trades and pickups");
    await waitFor(() => expect(screen.getByText(/Team 3 won by [\d.]+ pts/)).toBeTruthy());
    expect(urls.some((u) => u.includes(`/sleeper/leagues/${LEAGUE}/transactions?user=`))).toBe(
      true,
    );
  });

  it("asks for a league first when none is picked", () => {
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, CARD));
    render(
      <LeagueApp
        serverUrl="https://example.test"
        storage={new Store()}
        fetch={fetch}
        now={() => 0}
      />,
    );
    expect(screen.getByLabelText("Your Sleeper username")).toBeTruthy(); // the chooser, in place
  });
});

describe("Transactions as the season recap", () => {
  it("shows awards under the team names it was given", async () => {
    const named = { ...CARD, teamNames: { "3": "Gridiron Gang" } };
    const fetch: LeagueFetch = () => Promise.resolve(answer(200, named));
    render(
      <Transactions
        serverUrl="https://example.test"
        fetch={fetch}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        onKey={() => undefined}
        as="recap"
      />,
    );
    expect((await screen.findAllByText("Gridiron Gang")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Team 5").length).toBeGreaterThan(0);
  });
});

describe("Transactions as the all-league team", () => {
  it('says "(you)" once on the person\'s own team', async () => {
    const player = { playerId: "1", name: "Ace Alder", position: "QB", team: "CHI" };
    const card = {
      ...CARD,
      teamNames: { "3": "Gridiron Gang" },
      mine: 3,
      allLeague: {
        first: [{ ...player, fantasyTeam: 3, points: 99, weeks: 1, slot: "QB" }],
        second: [],
        pickup: null,
        benched: null,
        weeks: 9,
        over: false,
      },
    };
    const { container } = render(
      <Transactions
        serverUrl="https://example.test"
        fetch={() => Promise.resolve(answer(200, card))}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        onKey={() => undefined}
        as="stars"
      />,
    );
    await screen.findByText("Ace Alder");
    expect(container.textContent).toContain("Gridiron Gang (you)");
    expect(container.textContent).not.toContain("(you) (you)");
  });
});

describe("every trade and pickup can be seen", () => {
  // The real ESPN league snapshot (backend/tests/fixtures/espn/league/snapshots/
  // history.json) grades to 31 trades; test_espn_league_real.py pins that count.
  const many = (n: number, kind: "trade" | "waiver"): TransactionCard["moves"] =>
    Array.from({ length: n }, (_, i) => ({
      ...(CARD.moves[kind === "trade" ? 0 : 1] as TransactionCard["moves"][number]),
      week: i + 1,
      swing: 100 - i,
      sides: (CARD.moves[kind === "trade" ? 0 : 1] as TransactionCard["moves"][number]).sides.map(
        (s) => ({ ...s, gets: [`${kind} player ${i + 1}`] }),
      ),
    }));

  const show = (card: TransactionCard) =>
    render(
      <Transactions
        serverUrl="https://example.test"
        fetch={() => Promise.resolve(answer(200, card))}
        token={TOKEN}
        platform="espn"
        leagueId="555"
        onKey={() => undefined}
      />,
    );

  it.each([
    ["phone", false, 3],
    ["laptop", true, 4],
  ])("shows the top trades on a %s, then all 31 on request, and back", async (_, wide, top) => {
    vi.stubGlobal("matchMedia", () => ({
      matches: wide,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const { container } = show({ ...CARD, moves: many(31, "trade") });
    const button = await screen.findByRole("button", { name: "Show all 31 trades" });
    const tradeRows = () => container.querySelectorAll(".otl-trade").length;
    expect(tradeRows()).toBe(top);
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    expect(tradeRows()).toBe(31);
    expect(screen.getAllByText("trade player 31").length).toBeGreaterThan(0);
    const back = screen.getByRole("button", { name: `Show the top ${top} trades` });
    expect(back.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(back);
    expect(tradeRows()).toBe(top);
    // The charts wait under one line on a phone; the table has the same numbers.
    const chart = screen.getByRole("heading", { name: "Net points from moves, by team" });
    expect(chart.closest("details") !== null).toBe(!wide);
    vi.unstubAllGlobals();
  });

  // Every trade even and no pickup worth anything leaves only the biggest gap, which a
  // phone lists first below instead: a heading with nothing under it was left behind.
  it.each([
    ["phone", false, 0],
    ["laptop", true, 1],
  ])("has no empty leaderboard on a %s when only a trade's gap is left", async (_, wide, cards) => {
    vi.stubGlobal("matchMedia", () => ({
      matches: wide,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const trade = CARD.moves[0]!;
    // A gap of 9 with no points to either team: nothing for the other tiles to say.
    const even = { ...trade, swing: 9, sides: trade.sides.map((side) => ({ ...side, gain: 0 })) };
    const { container } = show({ ...CARD, moves: [even] });
    await screen.findByRole("heading", { name: "Trades, biggest gap first" });
    expect(container.querySelector(".otl-leadcard") === null).toBe(cards === 0);
    expect(screen.queryAllByText("League leaderboard")).toHaveLength(cards);
    vi.unstubAllGlobals();
  });

  it("lets every pickup be seen too", async () => {
    const { container } = show({ ...CARD, moves: many(12, "waiver") });
    fireEvent.click(await screen.findByRole("button", { name: "Show all 12 pickups" }));
    expect(container.querySelectorAll(".otl-pickup")).toHaveLength(12);
  });

  it("does not list a move that only dropped a player as a pickup", async () => {
    const [, pickup] = CARD.moves;
    const [mine] = pickup!.sides;
    show({ ...CARD, moves: [{ ...pickup!, sides: [{ ...mine!, gets: [], gives: ["Dan"] }] }] });
    expect(await screen.findByText("Nothing to grade yet")).toBeTruthy();
    expect(screen.queryByText("Best pickup")).toBeNull();
  });

  it("goes without the trades card in a league that only picked players up", async () => {
    show({ ...CARD, moves: many(2, "waiver") });
    expect(await screen.findByText("No trades to grade yet.")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /Trades, biggest gap/ })).toBeNull();
  });

  it("has no button when everything already fits", async () => {
    show({ ...CARD, moves: many(5, "trade") });
    await screen.findAllByText(/won by/);
    expect(screen.queryByRole("button", { name: /Show all/ })).toBeNull();
  });
});
