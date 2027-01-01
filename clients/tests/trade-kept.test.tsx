import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TradeLeagueOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { wishTradeTeam } from "../src/player/trade-wish";
import { TradeAnalyzer } from "../src/league/TradeAnalyzer";
import { readKept, tidy, writeKept, type KeptTrade } from "../src/league/trade-kept";
import { TRADE_KEY } from "../src/league/trade-key";
import { forgetOnDevice } from "../src/site/sign-out";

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
  teams: [
    team("1", [p("a", "Ann Give")]),
    team("2", [p("b", "Bo Get")]),
    team("3", [p("g", "Gale Sable")]),
  ],
};

const KEPT: KeptTrade = {
  teamA: "1",
  teamB: "2",
  givesA: ["a"],
  givesB: ["b"],
  view: "check",
  checked: true,
};

function memory(): TextStore & { removeItem(key: string): void } {
  const kept = new Map<string, string>();
  return {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
    removeItem: (key) => void kept.delete(key),
  };
}

describe("the kept trade", () => {
  it("is read back as it was written, each league its own", () => {
    const store = memory();
    writeKept(store, "sleeper:1", KEPT);
    writeKept(store, "espn:2", { ...KEPT, teamB: "3" });
    expect(readKept(store, "sleeper:1")).toEqual(KEPT);
    expect(readKept(store, "espn:2")?.teamB).toBe("3");
    expect(readKept(store, "sleeper:9")).toBeNull();
    expect(store.getItem(TRADE_KEY)).not.toContain("Ann");
  });

  it("is nothing for broken text, and no harm where the store throws", () => {
    const broken = memory();
    broken.setItem(TRADE_KEY, "{oops");
    expect(readKept(broken, "sleeper:1")).toBeNull();
    broken.setItem(TRADE_KEY, '{"sleeper:1":{"givesA":7,"view":"x"}}');
    expect(readKept(broken, "sleeper:1")).toMatchObject({ givesA: [], view: "check" });
    const full = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("full");
      },
    };
    expect(readKept(full, "sleeper:1")).toBeNull();
    expect(() => writeKept(full, "sleeper:1", KEPT)).not.toThrow();
  });

  it("drops a player who left, saying who, and an unknown team", () => {
    const moved = tidy({ ...KEPT, givesB: ["b", "g"] }, LEAGUE);
    expect(moved.trade.givesB).toEqual(["b"]);
    expect(moved.trade.checked).toBe(false);
    expect(moved.removed).toBe("Gale Sable isn't on that team any more, so he was taken out.");
    const unknown = tidy({ ...KEPT, teamB: "9" }, LEAGUE);
    expect(unknown.trade).toMatchObject({ teamB: "", givesB: [] });
  });

  it("says nothing when nothing is left", () => {
    expect(tidy({ ...KEPT, givesA: ["zz"], givesB: [] }, LEAGUE).removed).toBeNull();
  });

  it("is forgotten by signing out", () => {
    sessionStorage.setItem(TRADE_KEY, "{}");
    forgetOnDevice(memory());
    expect(sessionStorage.getItem(TRADE_KEY)).toBeNull();
  });
});

const answer = (body: unknown) => ({ status: 200, json: () => Promise.resolve(body) });

function show(tab: TextStore, leagueId = "55") {
  const checks: unknown[] = [];
  const fetch: LeagueFetch = (url, init) => {
    if (url.endsWith("/trade-analysis")) {
      checks.push(JSON.parse(init.body!));
      return Promise.resolve({ status: 503, json: () => Promise.resolve({}) });
    }
    return Promise.resolve(answer(LEAGUE));
  };
  const view = render(
    <TradeAnalyzer
      serverUrl="https://ontheclock.example"
      fetch={fetch}
      token="league-token-0123456789"
      platform="sleeper"
      leagueId={leagueId}
      username="me"
      tab={tab}
    />,
  );
  return { checks, view };
}

const removes = () => screen.queryAllByRole("button", { name: /^Remove / });

describe("on the page", () => {
  it("keeps the picks when the tab is left, and asks for the answer again", async () => {
    const tab = memory();
    writeKept(tab, "sleeper:55", KEPT);
    const { checks } = show(tab);
    await screen.findByRole("button", { name: "Remove Ann Give" });
    expect(screen.getByRole("button", { name: "Remove Bo Get" })).toBeTruthy();
    await waitFor(() => expect(checks).toHaveLength(1));
  });

  it("writes what is picked, and another league opens empty", async () => {
    const tab = memory();
    const first = show(tab);
    fireEvent.click(await screen.findByRole("checkbox", { name: /Ann Give/ }));
    await waitFor(() => expect(readKept(tab, "sleeper:55")?.givesA).toEqual(["a"]));
    first.view.unmount();
    show(tab, "77");
    await screen.findByRole("checkbox", { name: /Ann Give/ });
    expect(removes()).toHaveLength(0);
  });

  it("empties with Start over and brings it back with Undo", async () => {
    const tab = memory();
    writeKept(tab, "sleeper:55", { ...KEPT, checked: false });
    show(tab);
    fireEvent.click(await screen.findByRole("button", { name: "Start over" }));
    expect(removes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(removes()).toHaveLength(2));
  });

  it("says who was taken out", async () => {
    const tab = memory();
    writeKept(tab, "sleeper:55", { ...KEPT, givesB: ["b", "g"] });
    const { checks } = show(tab);
    expect(await screen.findByText(/Gale Sable isn't on that team any more/)).toBeTruthy();
    expect(checks).toHaveLength(0);
  });

  it("gives way to a team asked for from elsewhere", async () => {
    const tab = memory();
    writeKept(tab, "sleeper:55", KEPT);
    wishTradeTeam("3");
    show(tab);
    expect(await screen.findByLabelText("You get: team")).toHaveProperty("value", "3");
    expect(removes()).toHaveLength(0);
  });
});
