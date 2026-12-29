import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type {
  TradeLeagueOut,
  TradeSideOut,
  TradeThreeOut,
  TradeThreeRequest,
} from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { LeagueFetch, Platform } from "../src/league/load";
import { TradeAnalyzer } from "../src/league/TradeAnalyzer";
import { readKept, tidy, writeKept, type KeptTrade } from "../src/league/trade-kept";
import { threeSentence, whoWins } from "../src/league/TradeThree";

afterEach(cleanup);

const p = (playerId: string, name: string) => ({
  playerId,
  name,
  position: "WR",
  team: "KC",
  injury: null,
  rosPoints: 50,
});

const team = (teamId: string, player: ReturnType<typeof p>) => ({
  teamId,
  label: `Club ${teamId}`,
  mine: teamId === "1",
  record: "4-4",
  tendency: null,
  reserve: [],
  players: [player],
});

const ANN = p("a", "Ann Give");
const BO = p("b", "Bo Get");
const CY = p("c", "Cy Third");

const LEAGUE: TradeLeagueOut = {
  week: 9,
  weeksCounted: 5,
  projectionsAt: null,
  maxPlayers: 10,
  weeklySource: "sleeper",
  deadlineAt: null,
  deadlineWeek: null,
  keepsPlayers: false,
  teams: [team("1", ANN), team("2", BO), team("3", CY)],
};

const side = (
  teamId: string,
  gives: ReturnType<typeof p>,
  gets: ReturnType<typeof p>,
  value: number,
): TradeSideOut => ({
  teamId,
  label: `Club ${teamId}`,
  gives: [gives],
  gets: [gets],
  dropped: [],
  pointsGiven: 50,
  pointsGot: 50,
  pointsDelta: 0,
  lineupBefore: 500,
  lineupAfter: 500 + value,
  lineupDelta: value,
  value,
  starts: [],
  weekly: [],
});

const ANSWER: TradeThreeOut = {
  week: 9,
  weeksCounted: 5,
  projectionsAt: null,
  byesKnown: true,
  sides: [side("1", ANN, CY, 12), side("2", BO, ANN, -8), side("3", CY, BO, 0.1)],
};

function memory(): TextStore {
  const kept = new Map<string, string>();
  return {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
}

function show(tab = memory(), platform: Platform = "sleeper", league = LEAGUE) {
  const asked: TradeThreeRequest[] = [];
  const fetch: LeagueFetch = (url, init) => {
    if (url.endsWith("/trade-three")) {
      asked.push(JSON.parse(init.body!) as TradeThreeRequest);
      return Promise.resolve({ status: 200, json: () => Promise.resolve(ANSWER) });
    }
    return Promise.resolve({ status: 200, json: () => Promise.resolve(league) });
  };
  render(
    <TradeAnalyzer
      serverUrl="https://ontheclock.example"
      fetch={fetch}
      token="league-token-0123456789"
      platform={platform}
      leagueId="55"
      username="me"
      tab={tab}
    />,
  );
  return { asked, tab };
}

const tick = async (name: RegExp) => fireEvent.click(await screen.findByRole("checkbox", { name }));
const open = async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Add a third team" }));
  await screen.findByRole("button", { name: "Remove the third team" });
};
const check = () => screen.queryByRole("button", { name: "Check the trade" });

/** Both first picks, the third side open, and its player picked. */
async function build(tab = memory()) {
  const shown = show(tab);
  await tick(/Ann Give/);
  // The test screen is narrow or wide: the second roster may need opening.
  const second = screen.queryByRole("button", { name: "Add a player: You get" });
  if (second !== null) fireEvent.click(second);
  await tick(/Bo Get/);
  await open();
  await tick(/Cy Third/);
  return shown;
}

describe("three teams", () => {
  it("is only offered in a Sleeper league with a third team", async () => {
    show(memory(), "espn");
    await screen.findByRole("checkbox", { name: /Ann Give/ });
    expect(screen.queryByRole("button", { name: "Add a third team" })).toBeNull();
    cleanup();
    show(memory(), "sleeper", { ...LEAGUE, teams: LEAGUE.teams.slice(0, 2) });
    await screen.findByRole("checkbox", { name: /Ann Give/ });
    expect(screen.queryByRole("button", { name: "Add a third team" })).toBeNull();
  });

  it("says what is missing, then sends each player the next team round", async () => {
    const { asked } = show();
    await tick(/Ann Give/);
    await open();
    expect(screen.getByText("Club 3 gives nobody yet.")).toBeTruthy();
    expect(screen.getByText("You get nobody yet.")).toBeTruthy();
    expect(check()).toBeNull();
    await tick(/Cy Third/);
    fireEvent.click(screen.getByRole("button", { name: "Add a player: Second team gives" }));
    await tick(/Bo Get/);
    fireEvent.click(await screen.findByRole("button", { name: "Check the trade" }));
    await waitFor(() => expect(asked).toHaveLength(1));
    expect(asked[0]?.sides).toEqual([
      { team: "1", gives: [{ player: "a", to: "2" }] },
      { team: "2", gives: [{ player: "b", to: "3" }] },
      { team: "3", gives: [{ player: "c", to: "1" }] },
    ]);
  });

  it("hands the keyboard to the third side, and back", async () => {
    show();
    await open();
    expect(document.activeElement?.textContent).toBe("Third team gives");
    fireEvent.click(screen.getByRole("button", { name: "Remove the third team" }));
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Add a third team"));
  });

  it("moves a player to the other team with one tap", async () => {
    await build();
    fireEvent.click(
      screen.getByRole("button", { name: "to Club 2. Send Ann Give to Club 3 instead" }),
    );
    expect(screen.getByText("Club 2 gets nobody yet.")).toBeTruthy();
    expect(screen.getByRole("button", { name: /^to Club 3\. Send Ann Give/ })).toBeTruthy();
  });

  it("answers a line a team, yours first, with no odds line, and copies all three", async () => {
    await build();
    fireEvent.click(screen.getByRole("button", { name: "Check the trade" }));
    const result = await screen.findByRole("region", { name: "What this trade changes" });
    const names = within(result)
      .getAllByRole("heading", { level: 3 })
      .map((h) => h.textContent);
    expect(names.slice(0, 3)).toEqual(["Club 1 (you)", "Club 2", "Club 3"]);
    expect(within(result).getByText("You gain most. Club 2 loses.")).toBeTruthy();
    expect(result.textContent).not.toMatch(/came out ahead/);
    expect(threeSentence(ANSWER, LEAGUE)).toBe(
      "Three-team trade: I send Ann Give to Club 2. Club 2 sends Bo Get to Club 3. Club 3 sends Cy Third to me.",
    );
  });

  it("goes back to the two sides as they were when the third is removed", async () => {
    await build();
    fireEvent.click(screen.getByRole("button", { name: "Remove the third team" }));
    expect(screen.getByRole("button", { name: "Remove Ann Give" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Remove Bo Get" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Remove Cy Third" })).toBeNull();
    expect(screen.getByRole("button", { name: "Analyze trade" })).toBeTruthy();
  });

  it("is kept with the tab, and asked again where it had its answer", async () => {
    const { tab, asked } = await build();
    fireEvent.click(screen.getByRole("button", { name: "Check the trade" }));
    await waitFor(() => expect(readKept(tab, "sleeper:55")?.three?.checked).toBe(true));
    cleanup();
    const again = show(tab);
    await screen.findByRole("button", { name: "Remove Cy Third" });
    await waitFor(() => expect(again.asked).toHaveLength(1));
    expect(again.asked[0]).toEqual(asked[0]);
  });

  it("empties all three with Start over", async () => {
    await build();
    fireEvent.click(screen.getByRole("button", { name: "Start over" }));
    expect(screen.queryAllByRole("button", { name: /^Remove [ABC]/ })).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Remove Cy Third" })).toBeTruthy(),
    );
  });
});

describe("the words and what is kept", () => {
  it("names who gains and who loses", () => {
    const even = ANSWER.sides.map((s) => ({ ...s, value: 0 }));
    expect(whoWins(even, "1")).toBe("Nobody gains much. Nobody loses much.");
    const down = [side("1", ANN, CY, -9), side("2", BO, ANN, -8), side("3", CY, BO, 20)];
    expect(whoWins(down, "1")).toBe("Club 3 gains most. You and Club 2 lose.");
  });

  it("drops a third player who left, and picks another third team when it is taken", () => {
    const kept: KeptTrade = {
      teamA: "1",
      teamB: "3",
      givesA: ["a"],
      givesB: ["c"],
      view: "check",
      checked: false,
      three: { teamC: "3", givesC: ["c"], to: {}, checked: true },
    };
    const { trade, removed } = tidy(kept, LEAGUE);
    expect(trade.three).toEqual({ teamC: "2", givesC: [], to: {}, checked: false });
    expect(removed).toBe("Cy Third isn't on that team any more, so he was taken out.");
    const store = memory();
    writeKept(store, "sleeper:1", kept);
    expect(readKept(store, "sleeper:1")?.three).toEqual(kept.three);
  });
});
