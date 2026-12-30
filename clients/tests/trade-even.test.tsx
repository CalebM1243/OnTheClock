import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TradeAnalysisOut, TradeLeagueOut, TradeSideOut } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { TradeAnalyzer } from "../src/league/TradeAnalyzer";
import { lopsided } from "../src/league/TradeEven";

afterEach(cleanup);

const p = (playerId: string, name: string) => ({
  playerId,
  name,
  position: "WR",
  team: "KC",
  injury: null,
  rosPoints: 50,
});

const team = (teamId: string, players: ReturnType<typeof p>[]) => ({
  teamId,
  label: `Club ${teamId}`,
  mine: teamId === "1",
  record: "4-4",
  tendency: null,
  reserve: [],
  players,
});

const LEAGUE: TradeLeagueOut = {
  week: 9,
  weeksCounted: 5,
  projectionsAt: null,
  maxPlayers: 10,
  weeklySource: "sleeper",
  deadlineAt: null,
  deadlineWeek: null,
  keepsPlayers: false,
  teams: [team("1", [p("a", "Ann Give"), p("x", "Quill Ingram")]), team("2", [p("b", "Bo Get")])],
};

function side(teamId: string, value: number): TradeSideOut {
  return {
    teamId,
    label: `Club ${teamId}`,
    gives: [],
    gets: [],
    dropped: [],
    pointsGiven: 0,
    pointsGot: 0,
    pointsDelta: value,
    lineupBefore: 0,
    lineupAfter: value,
    lineupDelta: value,
    value,
    starts: [],
    weekly: [],
  };
}

function analysis(mine: number, theirs: number): TradeAnalysisOut {
  return {
    week: 9,
    weeksCounted: 5,
    sides: [side("1", mine), side("2", theirs)],
    projectionsAt: null,
    confidence: { favoured: mine >= theirs ? "1" : "2", gap: Math.abs(mine - theirs), rate: 0.6 },
    byesKnown: true,
  };
}

const answer = (body: unknown) => ({ status: 200, json: () => Promise.resolve(body) });

/** Checks Ann for Bo; the first answer is `first`, later ones are even. */
async function check(first: TradeAnalysisOut, rows: unknown[], more: Partial<TradeLeagueOut> = {}) {
  const sent: { url: string; body: Record<string, unknown> }[] = [];
  let checks = 0;
  const fetch: LeagueFetch = (url, init) => {
    if (init.body !== undefined) sent.push({ url, body: JSON.parse(init.body) });
    if (url.endsWith("/trade-even"))
      return Promise.resolve(answer({ weeksCounted: 5, players: rows }));
    if (url.endsWith("/trade-analysis")) {
      checks += 1;
      return Promise.resolve(answer(checks === 2 ? analysis(5, -2) : first));
    }
    return Promise.resolve(answer({ ...LEAGUE, ...more }));
  };
  render(
    <TradeAnalyzer
      serverUrl="https://ontheclock.example"
      fetch={fetch}
      token="league-token-0123456789"
      platform="sleeper"
      leagueId="55"
      username="me"
    />,
  );
  fireEvent.click(await screen.findByRole("checkbox", { name: /Ann Give/ }));
  fireEvent.click(screen.getByRole("checkbox", { name: /Bo Get/ }));
  await screen.findByRole("heading", { name: "What this trade changes" });
  return { sent };
}

const ROW = {
  player: p("x", "Quill Ingram"),
  fromTeam: "1",
  sides: [side("1", 4.5), side("2", -2)],
};

describe("closer to even", () => {
  it("names a player, puts him in with a tap and takes him out with Undo", async () => {
    const { sent } = await check(analysis(20, -30), [ROW]);
    const row = await screen.findByRole("button", { name: /Add Quill Ingram/ });
    expect(row.textContent).toContain("you +0.9, they −0.4 a week");
    fireEvent.click(row);
    await screen.findByText(/Added Quill Ingram/);
    const checked = () => sent.filter((s) => s.url.endsWith("/trade-analysis"));
    await waitFor(() => expect(checked().at(-1)!.body.aGives).toEqual(["a", "x"]));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    // Back to a trade already asked: its answer returns, and nothing is sent.
    await waitFor(() => expect(screen.queryByText(/Added Quill Ingram/)).toBeNull());
    expect(screen.queryByText("Checking…")).toBeNull();
    expect(checked()).toHaveLength(2);
    expect(sent.find((s) => s.url.endsWith("/trade-even"))!.body).toMatchObject({
      team: "1",
      keep: [],
      aGives: ["a"],
    });
  });

  it("asks for more when the trade costs you", async () => {
    await check(analysis(-20, 30), [{ ...ROW, fromTeam: "2" }]);
    expect(await screen.findByRole("heading", { name: "Ask for more" })).toBeTruthy();
    expect(await screen.findByRole("button", { name: /Ask for Quill Ingram/ })).toBeTruthy();
  });

  it("says when nobody helps", async () => {
    await check(analysis(20, -30), []);
    expect(
      await screen.findByText("No single player makes this closer without hurting you."),
    ).toBeTruthy();
  });

  it.each([
    ["an even trade", analysis(3, -3), {}],
    ["a league past its deadline", analysis(20, -30), { deadlineWeek: 8 }],
  ])("is not shown for %s", async (_, first, more) => {
    const { sent } = await check(first, [ROW], more);
    expect(screen.queryByRole("heading", { name: /Closer to even|Ask for more/ })).toBeNull();
    expect(sent.some((s) => s.url.endsWith("/trade-even"))).toBe(false);
  });

  it("is one-sided only past two points a week", () => {
    expect(lopsided(analysis(5, -10), "1")).toBeNull();
    expect(lopsided(analysis(5, -11), "1")).toBe("even");
    expect(lopsided(analysis(-11, 5), "1")).toBe("more");
    expect(lopsided(analysis(-11, -11), "1")).toBeNull();
    expect(lopsided(analysis(20, -30), null)).toBeNull();
  });
});
