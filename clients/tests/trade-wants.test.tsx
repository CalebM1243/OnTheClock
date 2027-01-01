import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { StrengthsOut, TradeIdeasOut, TradeLeagueOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { TradeAnalyzer } from "../src/league/TradeAnalyzer";
import { loadTradeIdeas } from "../src/league/trade-load";
import { KEEP_KEY, keptIn, positionsOf, rememberKept } from "../src/league/TradeWants";

afterEach(cleanup);

const SERVER = "https://ontheclock.example";
const TOKEN = "league-token-0123456789";

function p(id: string, name: string, position: string) {
  return { playerId: id, name, position, team: "KC", injury: null, rosPoints: 50 };
}

function team(teamId: string, mine: boolean, players: ReturnType<typeof p>[]) {
  return {
    teamId,
    label: `Team ${teamId}`,
    mine,
    record: "4-4",
    tendency: null,
    reserve: [],
    players,
  };
}

const LEAGUE: TradeLeagueOut = {
  week: 9,
  weeksCounted: 6,
  projectionsAt: null,
  maxPlayers: 10,
  weeklySource: "sleeper",
  deadlineAt: null,
  deadlineWeek: null,
  keepsPlayers: false,
  teams: [
    team("1", true, [p("r1", "Star Back", "RB"), p("w1", "Wide One", "WR")]),
    team("2", false, [p("q2", "Their Passer", "QB"), p("t2", "Their End", "TE")]),
  ],
};

const EMPTY: TradeIdeasOut = {
  week: 9,
  weeksCounted: 6,
  hidden: false,
  unavailable: null,
  projectionsAt: null,
  offers: { available: false, offers: [] },
  ideas: [],
};

const slot = (position: string, place: number) => ({ position, place, points: 10 });

function strengths(places: Record<string, number>): StrengthsOut {
  const positions = Object.entries(places).map(([name, place]) => slot(name, place));
  return {
    week: 9,
    weeks: 5,
    teams: [1, 2, 3, 4].map((t) => ({ team: t, positions })),
  };
}

function memory(): TextStore & { readonly kept: Map<string, string> } {
  const kept = new Map<string, string>();
  return {
    kept,
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
}

const answer = (body: unknown) => ({ status: 200, json: () => Promise.resolve(body) });

function show(found: TradeIdeasOut = EMPTY, storage = memory()) {
  const asked: unknown[] = [];
  const fetch: LeagueFetch = (url, init) => {
    if (url.endsWith("/trade-ideas")) {
      asked.push(JSON.parse(String(init.body)));
      return Promise.resolve(answer(found));
    }
    if (url.endsWith("/strengths")) {
      return Promise.resolve(answer(strengths({ QB: 1, RB: 2, WR: 4, K: 3 })));
    }
    return Promise.resolve(answer(LEAGUE));
  };
  render(
    <TradeAnalyzer
      serverUrl={SERVER}
      fetch={fetch}
      token={TOKEN}
      platform="sleeper"
      leagueId="55"
      username="me"
      storage={storage}
    />,
  );
  return { asked, storage };
}

const open = async () =>
  fireEvent.click(await screen.findByRole("button", { name: "Find a trade" }));

describe("the positions offered", () => {
  it("are the ones the league starts, with the weakest marked thin", () => {
    expect(positionsOf(LEAGUE, strengths({ QB: 1, RB: 2, WR: 4, K: 3 }), "1")).toEqual({
      offered: ["QB", "RB", "WR"],
      thin: "WR",
    });
    expect(positionsOf(LEAGUE, strengths({ QB: 1, RB: 2 }), "1").thin).toBeNull();
  });

  it("are the league's players' positions until the strengths are read", () => {
    expect(positionsOf(LEAGUE, null, "1")).toEqual({
      offered: ["QB", "RB", "WR", "TE"],
      thin: null,
    });
  });
});

describe("the players kept", () => {
  it("are remembered per league, five at most", () => {
    const storage = memory();
    rememberKept(storage, "sleeper:1", ["a", "b", "c", "d", "e", "f"]);
    expect(keptIn(storage, "sleeper:1")).toEqual(["a", "b", "c", "d", "e"]);
    expect(keptIn(storage, "sleeper:2")).toEqual([]);
    rememberKept(storage, "sleeper:1", []);
    expect(storage.kept.get(KEEP_KEY)).toBe("{}");
    storage.setItem(KEEP_KEY, "nonsense");
    expect(keptIn(storage, "sleeper:1")).toEqual([]);
  });
});

describe("narrowed ideas", () => {
  it("sends only what was asked for", async () => {
    const sent: string[] = [];
    const fetch: LeagueFetch = (_url, init) => {
      sent.push(String(init.body));
      return Promise.resolve(answer(EMPTY));
    };
    const ask = (...rest: [Parameters<typeof loadTradeIdeas>[7], string | null, string[]]) =>
      loadTradeIdeas(fetch, SERVER, TOKEN, "sleeper", "55", "1", 100, ...rest);
    await ask(null, null, []);
    await ask(null, "RB", ["w1"]);
    await ask({ kind: "give", playerId: "w1", name: "Wide One" }, "RB", ["w1"]);
    expect(sent.map((s) => JSON.parse(s) as unknown)).toEqual([
      { team: "1" },
      { team: "1", wants: "RB", keep: ["w1"] },
      { team: "1", give: "w1" },
    ]);
  });

  it("asks for a position, says when nothing passes, and goes back", async () => {
    const { asked } = show();
    await open();
    await screen.findByText("No trade looks worth offering this week.");
    await screen.findByText("thin");
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    await screen.findByText("No trade for a running back passes our checks.");
    expect(asked.at(-1)).toEqual({ team: "1", wants: "RB" });
    fireEvent.click(screen.getByRole("button", { name: "Back to best overall" }));
    await screen.findByText("No trade looks worth offering this week.");
    expect(asked.at(-1)).toEqual({ team: "1" });
  });

  it("keeps the ticked players out once asked, and remembers them", async () => {
    const storage = memory();
    rememberKept(storage, "sleeper:55", ["gone"]);
    const { asked } = show(EMPTY, storage);
    await open();
    await screen.findByText("No trade looks worth offering this week.");
    expect(asked).toEqual([{ team: "1" }]);
    fireEvent.click(screen.getByText("Keep these"));
    fireEvent.click(document.querySelector<HTMLInputElement>(".otl-spare input")!);
    expect(asked).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Look again with these" }));
    await screen.findByText("No trade that leaves you the players you keep passes our checks.");
    expect(asked.at(-1)).toEqual({ team: "1", keep: ["r1"] });
    expect(keptIn(storage, "sleeper:55")).toEqual(["r1"]);
    fireEvent.click(screen.getByRole("button", { name: "Look without keeping anyone" }));
    await waitFor(() => expect(asked.at(-1)).toEqual({ team: "1" }));
    expect(keptIn(storage, "sleeper:55")).toEqual([]);
  });

  it("shows no row where there can be no ideas", async () => {
    show({ ...EMPTY, unavailable: "Trade ideas start in week 4." });
    await open();
    await screen.findByText("Trade ideas start in week 4.");
    expect(screen.queryByRole("button", { name: "Best overall" })).toBeNull();
    expect(screen.queryByText("Keep these")).toBeNull();
  });
});
