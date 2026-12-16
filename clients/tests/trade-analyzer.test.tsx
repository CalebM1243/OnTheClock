import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TradeAnalysisOut, TradeLeagueOut, TradeSideOut } from "../src/core/api.gen";
import { TradeAnalyzer, teamName, verdict } from "../src/league/TradeAnalyzer";
import type { LeagueFetch } from "../src/league/load";
import {
  analyzeTrade,
  lineupNote,
  loadTradeLeague,
  looksLikeAnalysis,
  looksLikeTradeLeague,
  oddsChange,
  percent,
  signed,
} from "../src/league/trade-load";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const SERVER = "https://ontheclock.example";

function p(id: string, name: string, position: string, rosPoints: number) {
  return { playerId: id, name, position, team: "KC", injury: null, rosPoints };
}

const TRADE_LEAGUE: TradeLeagueOut = {
  week: 9,
  weeksCounted: 6,
  projectionsAt: "2026-12-15T12:00:00Z",
  maxPlayers: 10,
  teams: [
    {
      teamId: "1",
      label: "Little Lambs",
      mine: true,
      record: "6-2",
      reserve: [],
      players: [p("r1", "Star Back", "RB", 120), p("w1", "Wide One", "WR", 80)],
    },
    {
      teamId: "2",
      label: "Rams",
      mine: false,
      record: "3-5",
      reserve: ["w2"],
      players: [p("r2", "Other Back", "RB", 90), { ...p("w2", "Hurt Guy", "WR", 0), injury: "IR" }],
    },
  ],
};

function side(over: Partial<TradeSideOut>): TradeSideOut {
  return {
    teamId: "1",
    label: "Little Lambs",
    gives: [p("r1", "Star Back", "RB", 120)],
    gets: [p("r2", "Other Back", "RB", 90)],
    dropped: [],
    pointsBefore: 600,
    pointsAfter: 570,
    delta: -30,
    naiveDelta: -30,
    oddsBefore: { playoffs: 0.81, title: 0.2 },
    oddsAfter: { playoffs: 0.74, title: 0.15 },
    ...over,
  };
}

const ANALYSIS: TradeAnalysisOut = {
  week: 9,
  weeksCounted: 6,
  oddsNote: null,
  projectionsAt: null,
  sides: [
    side({}),
    side({
      teamId: "2",
      label: "Rams",
      gives: [p("r2", "Other Back", "RB", 90)],
      gets: [p("r1", "Star Back", "RB", 120)],
      dropped: [p("w2", "Hurt Guy", "WR", 0)],
      delta: 30,
      naiveDelta: 30,
      oddsBefore: { playoffs: 0.3, title: 0.05 },
      oddsAfter: { playoffs: 0.42, title: 0.08 },
    }),
  ],
};

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

describe("trade analyzer data", () => {
  it("formats odds, points and verdicts", () => {
    expect(percent(0.456)).toBe("46%");
    expect(oddsChange(0.3, 0.42)).toBe("+12 pts");
    expect(oddsChange(0.5, 0.46)).toBe("-4 pts");
    expect(oddsChange(0.5, 0.501)).toBe("no change");
    expect(signed(3)).toBe("+3.0");
    expect(signed(-2.25)).toBe("-2.3");
    expect(signed(0)).toBe("0.0");
    expect(verdict(ANALYSIS)).toBe("On projected lineup points, Rams gains 60 more");
    const even = { ...ANALYSIS, sides: [side({ delta: 1 }), side({ delta: -1 })] };
    expect(verdict(even)).toBe("About even on projected lineup points");
    expect(teamName(TRADE_LEAGUE.teams[0]!)).toBe("Little Lambs (you) · 6-2");
  });

  it("says when adding up points would mislead", () => {
    expect(lineupNote(side({ delta: -30, naiveDelta: -32 }))).toBe("");
    expect(lineupNote(side({ delta: 10, naiveDelta: 60 }))).toContain("sit on the bench");
    expect(lineupNote(side({ delta: -5, naiveDelta: -60 }))).toContain("was sitting on the bench");
  });

  it("checks the server's answers", () => {
    expect(looksLikeTradeLeague(TRADE_LEAGUE)).toBe(true);
    expect(looksLikeTradeLeague({ week: 1, weeksCounted: 2, teams: [{}] })).toBe(false);
    expect(looksLikeTradeLeague(null)).toBe(false);
    expect(looksLikeAnalysis(ANALYSIS)).toBe(true);
    expect(looksLikeAnalysis({ week: 1, sides: [] })).toBe(false);
  });

  it("reads the league with the user and the key, and maps failures", async () => {
    const seen: string[] = [];
    const ok: LeagueFetch = (url, init) => {
      seen.push(`${url} ${init.headers.Authorization ?? ""}`);
      return Promise.resolve(answer(200, TRADE_LEAGUE));
    };
    const loaded = await loadTradeLeague(ok, SERVER, TOKEN, "sleeper", LEAGUE, "me_user");
    expect(loaded.kind).toBe("ok");
    expect(seen).toEqual([
      `${SERVER}/api/v1/sleeper/leagues/${LEAGUE}/trade-league?user=me_user Bearer ${TOKEN}`,
    ]);
    const espn: string[] = [];
    await loadTradeLeague(
      (url) => {
        espn.push(url);
        return Promise.resolve(answer(404));
      },
      SERVER,
      TOKEN,
      "espn",
      "123",
      "ignored",
    );
    expect(espn).toEqual([`${SERVER}/api/v1/espn/leagues/123/trade-league`]);
    const cases: [number, string][] = [
      [401, "needs-key"],
      [404, "wasn't found"],
      [409, "regular season"],
      [429, "Wait a minute"],
      [500, "answered 500"],
    ];
    for (const [status, expected] of cases) {
      const r = await loadTradeLeague(
        () => Promise.resolve(answer(status)),
        SERVER,
        TOKEN,
        "sleeper",
        LEAGUE,
        null,
      );
      expect(
        r.kind === "needs-key" ? "needs-key" : r.kind === "problem" ? r.message : "",
      ).toContain(expected);
    }
    const odd = await loadTradeLeague(
      () => Promise.resolve(answer(200, { nope: 1 })),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      null,
    );
    expect(odd).toMatchObject({ kind: "problem" });
    const thrown = await loadTradeLeague(
      () => Promise.reject(new Error("offline")),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      null,
    );
    expect(thrown).toMatchObject({ kind: "problem", message: expect.stringContaining("reach") });
  });

  it("posts the trade and shows the server's reason for a refused one", async () => {
    const sent: { method?: string; body?: string; type?: string }[] = [];
    const trade = { teamA: "1", teamB: "2", aGives: ["r1"], bGives: ["r2"] };
    const done = await analyzeTrade(
      (_url, init) => {
        sent.push({
          ...(init.method === undefined ? {} : { method: init.method }),
          ...(init.body === undefined ? {} : { body: init.body }),
          ...(init.headers["Content-Type"] === undefined
            ? {}
            : { type: init.headers["Content-Type"] }),
        });
        return Promise.resolve(answer(200, ANALYSIS));
      },
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      trade,
    );
    expect(done.kind).toBe("ok");
    expect(sent).toEqual([
      { method: "POST", body: JSON.stringify(trade), type: "application/json" },
    ]);
    const refused = await analyzeTrade(
      () => Promise.resolve(answer(422, { detail: "a player offered is not on that team" })),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      trade,
    );
    expect(refused).toEqual({ kind: "problem", message: "A player offered is not on that team." });
    const validation = await analyzeTrade(
      () => Promise.resolve(answer(422, { detail: [{ loc: ["body"] }] })),
      SERVER,
      TOKEN,
      "sleeper",
      LEAGUE,
      trade,
    );
    expect(validation).toEqual({ kind: "problem", message: "That trade can't be analyzed." });
  });
});

describe("trade analyzer page", () => {
  it("picks players, analyzes, and shows both sides", async () => {
    const posted: string[] = [];
    const fetchFn: LeagueFetch = (_url, init) => {
      if (init.method === "POST") {
        posted.push(init.body ?? "");
        return Promise.resolve(answer(200, ANALYSIS));
      }
      return Promise.resolve(answer(200, TRADE_LEAGUE));
    };
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetchFn}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        username="me_user"
      />,
    );
    await screen.findByText("Trade analyzer");
    const button = screen.getByRole("button", { name: "Analyze trade" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/Star Back/));
    fireEvent.click(screen.getByLabelText(/Other Back/));
    expect(screen.getAllByText(/IR/).length).toBeGreaterThan(0);
    fireEvent.click(button);
    await screen.findByText("On projected lineup points, Rams gains 60 more");
    expect(JSON.parse(posted[0] ?? "{}")).toEqual({
      teamA: "1",
      teamB: "2",
      aGives: ["r1"],
      bGives: ["r2"],
    });
    expect(screen.getByText("-30.0 pts", { exact: false })).toBeTruthy();
    expect(screen.getByText("Has to drop Hurt Guy to fit the roster.")).toBeTruthy();
    expect(screen.getByText(/30% → 42%/)).toBeTruthy();
    expect(screen.getByText(/Estimate, not a promise/)).toBeTruthy();
    expect(screen.getByText(/76 real 2025 Sleeper trades/)).toBeTruthy();
    // Changing a pick clears the old answer.
    fireEvent.click(screen.getByLabelText(/Wide One/));
    await waitFor(() =>
      expect(screen.queryByText("On projected lineup points, Rams gains 60 more")).toBeNull(),
    );
  });

  it("asks for the key, and can try again after a failure", async () => {
    let calls = 0;
    const fetchFn: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(answer(calls === 1 ? 500 : 401));
    };
    render(
      <TradeAnalyzer
        serverUrl={SERVER}
        fetch={fetchFn}
        token={TOKEN}
        platform="espn"
        leagueId="123"
        username={null}
      />,
    );
    await screen.findByText(/answered 500/);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText(/access key/);
  });
});
