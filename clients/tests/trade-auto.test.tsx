import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { TradeAnalysisOut, TradeLeagueOut, TradeSideOut } from "../src/core/api.gen";
import { STILL_MS } from "../src/league/auto-answer";
import type { LeagueFetch, Platform } from "../src/league/load";
import { TradeAnalyzer } from "../src/league/TradeAnalyzer";

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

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
  teams: [team("1", [p("a", "Ann Give"), p("c", "Cy Too")]), team("2", [p("b", "Bo Get")])],
};

const side = (teamId: string, value: number): TradeSideOut => ({
  teamId,
  label: `Club ${teamId}`,
  gives: [],
  gets: [],
  dropped: [],
  pointsGiven: 0,
  pointsGot: 0,
  pointsDelta: 0,
  lineupBefore: 0,
  lineupAfter: value,
  lineupDelta: value,
  value,
  starts: [],
  weekly: [],
});

const answer = (value: number): TradeAnalysisOut => ({
  week: 9,
  weeksCounted: 5,
  projectionsAt: null,
  byesKnown: true,
  confidence: { favoured: "1", gap: 1, rate: 0.6 },
  sides: [side("1", value), side("2", -value)],
});

/** Each question waits until it is answered here. */
function show(platform: Platform = "sleeper") {
  const asked: { gives: string[]; reply: (status: number, value?: number) => Promise<void> }[] = [];
  const fetch: LeagueFetch = (url, init) => {
    if (!url.endsWith("/trade-analysis")) {
      return Promise.resolve({ status: 200, json: () => Promise.resolve(LEAGUE) });
    }
    return new Promise((done) => {
      asked.push({
        gives: (JSON.parse(init.body!) as { aGives: string[] }).aGives,
        reply: (status, value = 10) =>
          act(async () => {
            done({ status, json: () => Promise.resolve(answer(value)) });
            await vi.advanceTimersByTimeAsync(0);
          }),
      });
    });
  };
  render(
    <TradeAnalyzer
      serverUrl="https://ontheclock.example"
      fetch={fetch}
      token="league-token-0123456789"
      platform={platform}
      leagueId="55"
      username="me"
    />,
  );
  return asked;
}

const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const tick = async (name: RegExp) => {
  const box = screen.queryByRole("checkbox", { name });
  if (box === null) {
    const add = screen.getAllByRole("button", { name: /^Add a player/ });
    fireEvent.click(add[name.source.startsWith("Bo") ? add.length - 1 : 0]!);
    await wait(0);
  }
  fireEvent.click(screen.getByRole("checkbox", { name }));
  await wait(0);
};
const bar = () => document.querySelector("[data-analyze]")?.textContent;
const said = () => document.querySelector(".otl-answer-box [role=status]")?.textContent;

async function picked(platform: Platform = "sleeper") {
  const asked = show(platform);
  await wait(0);
  await tick(/Ann Give/);
  await tick(/Bo Get/);
  return asked;
}

describe("the answer by itself", () => {
  it("sends one question for quick picks, once they are still", async () => {
    const asked = await picked();
    await wait(STILL_MS - 100);
    await tick(/Cy Too/);
    await wait(STILL_MS - 100);
    expect(asked).toHaveLength(0);
    await wait(100);
    expect(asked.map((q) => q.gives)).toEqual([["a", "c"]]);
    expect(bar()).toContain("Checking…");
    await asked[0]!.reply(200);
    expect(bar()).toContain("+2.0 a week");
    expect(said()).toBe("Better for you: +2.0 a week.");
    expect(screen.queryByRole("button", { name: "Analyze trade" })).toBeNull();
  });

  it("never shows a late old answer, and asks nothing for an earlier trade", async () => {
    const asked = await picked();
    await wait(STILL_MS);
    await asked[0]!.reply(200, 10);
    await tick(/Cy Too/);
    // The old one stays, dimmed, and is said to no one as the new one.
    expect(screen.getByText("What this trade changes").closest("[inert]")).not.toBeNull();
    expect(said()).toBe("");
    await wait(STILL_MS);
    await tick(/Cy Too/);
    expect(bar()).toContain("+2.0 a week");
    await asked[1]!.reply(200, -40);
    expect(bar()).toContain("+2.0 a week");
    await tick(/Cy Too/);
    expect(bar()).toContain("−8.0 a week");
    await wait(STILL_MS);
    expect(asked).toHaveLength(2);
  });

  it("says the limit and waits for a tap: no loop", async () => {
    const asked = await picked();
    await wait(STILL_MS);
    await asked[0]!.reply(429);
    expect(screen.getByRole("alert").textContent).toBe("Too many tries from here. Wait a minute.");
    await wait(60_000);
    expect(asked).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await wait(0);
    expect(asked).toHaveLength(2);
    await asked[1]!.reply(200);
    expect(bar()).toContain("+2.0 a week");
    expect(screen.queryByRole("button", { name: "Check again" })).toBeNull();
  });

  it("folds the finished side on a phone when the other is opened", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    show();
    await wait(0);
    await tick(/Ann Give/);
    expect(screen.getByRole("searchbox", { name: "Search players: You give" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add a player: You get" }));
    await wait(0);
    expect(screen.queryByRole("searchbox", { name: "Search players: You give" })).toBeNull();
    expect(screen.getByRole("searchbox", { name: "Search players: You get" })).toBeTruthy();
    vi.unstubAllGlobals();
  });

  it("works the same in an ESPN league", async () => {
    const asked = await picked("espn");
    await wait(STILL_MS);
    expect(asked).toHaveLength(1);
  });
});
