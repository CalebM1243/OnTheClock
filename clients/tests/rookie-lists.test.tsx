/** Before a rookie draft the Board, the cheat sheet and the Dynasty page list rookies (#1578). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import { usedLine } from "../src/cheatsheet/SettingsForm";
import { cleanSettings } from "../src/cheatsheet/settings";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";
import { NO_ROOKIES } from "../src/core/no-rookies";
import type { TextStore } from "../src/dashboard/remembered";
import { filterPlayers } from "../src/dynasty/ValueTables";
import {
  DEFAULT_SETUP,
  cleanSetup,
  loadSetup,
  saveSetup,
  setupFromSleeper,
  sheetSettings,
  type LeagueSetup,
} from "../src/site/league-setup";

afterEach(cleanup);

class Store implements TextStore {
  readonly data = new Map<string, string>();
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

const ROOKIE = { id: "900", rounds: 4, picks: [4, 28, 33] };

const league: LeagueSetup = {
  ...DEFAULT_SETUP,
  source: { kind: "sleeper", id: "900" },
  platform: "sleeper",
};

describe("the saved league", () => {
  it("keeps a rookie draft for the league it was read from, and no other", () => {
    expect(cleanSetup({ ...league, rookie: ROOKIE }).rookie).toEqual(ROOKIE);
    const other = cleanSetup(
      { source: { kind: "sleeper", id: "901" } },
      { ...league, rookie: ROOKIE },
    );
    expect("rookie" in other).toBe(false);
    expect(
      "rookie" in cleanSetup({ source: { kind: "typed" } }, { ...league, rookie: ROOKIE }),
    ).toBe(false);
  });

  it("opens a league saved without it, or with one that is no rookie draft", () => {
    expect(cleanSetup(league)).toEqual(league);
    for (const bad of [null, 4, { id: "900" }, { id: "900", rounds: 0, picks: [] }]) {
      expect("rookie" in cleanSetup({ ...league, rookie: bad })).toBe(false);
    }
    const store = new Store();
    saveSetup(store, { ...league, rookie: ROOKIE });
    expect(loadSetup(store).rookie).toEqual(ROOKIE);
  });

  it("is read from the league, and goes when a later read says it is not one", () => {
    const format = {
      teams: 12,
      scoring: "ppr",
      tePremium: 0,
      draftType: "linear",
      budget: 200,
      slot: 4,
      lineup: "1qb",
      flex: 1,
      bench: 6,
      kicker: false,
      passTd: 4,
      starters: [],
    } as unknown as Parameters<typeof setupFromSleeper>[0];
    const read = setupFromSleeper(
      { ...format, rookieDraft: true, draftRounds: 4, myPicks: [4, 28, 33] },
      "900",
    );
    const saved = cleanSetup(read, league);
    expect(saved.rookie).toEqual(ROOKIE);
    expect("rookie" in cleanSetup(setupFromSleeper(format, "900"), saved)).toBe(false);
  });

  it("asks the cheat sheet for rookies only then", () => {
    expect(sheetSettings(league).pool).toBe("all");
    expect(sheetSettings({ ...league, rookie: ROOKIE }).pool).toBe("rookies");
    expect(cleanSettings({ pool: "rookies" }).pool).toBe("rookies");
    expect(cleanSettings({ pool: "old" }).pool).toBe("all");
  });
});

const player = (n: number, adp: number | null): BoardPlayer => ({
  playerId: `${n}`,
  name: `Player ${n}`,
  position: "RB",
  team: "KC",
  points: 300 - n,
  value: 100 - n,
  valueRank: n,
  overallTier: 1,
  positionTier: 1,
  adp,
  adpGap: null,
  label: null,
  adpChange: null,
  injury: null,
  bye: null,
});

const board = (players: BoardPlayer[]): BoardOut => ({
  season: "2027",
  standsInFor: null,
  picksFrom: "sleeper",
  unread: false,
  source: "madeup",
  teams: 12,
  ppr: 1,
  passTd: 4,
  superflex: false,
  listField: "adp_ppr",
  adpSeason: null,
  researchUsed: false,
  adpDays: 7,
  historyDays: 8,
  replacement: { RB: 150 },
  players,
});

function open(setup: LeagueSetup, rookies: BoardPlayer[] = [player(1, null), player(2, null)]) {
  const asked: string[] = [];
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k" }));
  saveSetup(store, setup);
  render(
    <BoardApp
      serverUrl="https://x.test"
      storage={store}
      fetch={(url) => {
        asked.push(url);
        const all = [player(1, 3), player(2, 9), player(3, 12)];
        const answer = url.includes("/api/v1/board?")
          ? board(url.includes("pool=rookies") ? rookies : all)
          : url.includes("/notes")
            ? []
            : {};
        return Promise.resolve({ status: 200, json: () => Promise.resolve(answer) });
      }}
    />,
  );
  return asked;
}

describe("the Board before a rookie draft", () => {
  it("lists rookies with no average picks, and one link to everyone", async () => {
    const asked = open({ ...league, rookie: ROOKIE });
    await screen.findByRole("heading", { name: "Rookies for your draft" });
    expect(asked.some((u) => u.includes("pool=rookies"))).toBe(true);
    expect(screen.queryByRole("button", { name: "Bargains" })).toBeNull();
    expect(screen.queryByTitle("Average draft position")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show every player" }));
    await screen.findByRole("heading", { name: "Overall tiers" });
    await waitFor(() => expect(screen.getAllByTitle("Average draft position")).toHaveLength(3));
    expect(screen.getByRole("button", { name: "Bargains" })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Show rookies only" }));
    await screen.findByRole("heading", { name: "Rookies for your draft" });
  });

  it("numbers its tiers from 1, and leaves out positions the league has no spot for", async () => {
    const row = (n: number, position: string, overallTier: number, positionTier: number) =>
      ({ ...player(n, null), position, overallTier, positionTier }) as BoardPlayer;
    const list = [
      row(1, "RB", 6, 4),
      row(2, "WR", 9, 5),
      row(3, "RB", 9, 7),
      row(4, "K", 11, 2),
      row(5, "WR", 0, 0),
    ];
    const tiers = () => screen.getByRole("status").textContent;
    open({ ...league, slots: { QB: 1, RB: 2, BN: 6 }, rookie: ROOKIE }, list);
    await screen.findByText("Player 1");
    expect(screen.queryByText("Player 4")).toBeNull();
    expect(tiers()).toContain("4 players in 2 tiers");
    expect(screen.getByRole("button", { name: "Tier 1, 1 player" })).toBeDefined();
    expect(screen.getByRole("button", { name: "Tier 2, 2 players" })).toBeDefined();
    const chips = screen.getByRole("group", { name: "Position" });
    expect([...chips.querySelectorAll("button[data-pos]")].map((b) => b.textContent)).toEqual([
      "All",
      "RB",
      "WR",
    ]);
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(screen.getByRole("button", { name: "Tier 2, 1 player" })).toBeDefined();
    cleanup();
    sessionStorage.clear(); // a new visit: the position chosen above was kept for this one
    open({ ...league, slots: { QB: 1, K: 1, BN: 6 }, rookie: ROOKIE }, list);
    expect(await screen.findByText("Player 4")).toBeDefined();
  });

  it("says the rookie draft's rounds on the cheat sheet before it is made", () => {
    expect(usedLine({ ...league, rookie: ROOKIE })).toBe("4 rounds, rookies only");
  });

  it("says when the rookies will show while there are none", async () => {
    open({ ...league, rookie: ROOKIE }, []);
    expect(await screen.findByText(NO_ROOKIES)).toBeDefined();
  });

  it("is as before for any other league", async () => {
    const asked = open(league);
    await screen.findByRole("heading", { name: "Overall tiers" });
    expect(asked.some((u) => u.includes("pool="))).toBe(false);
    expect(screen.queryByRole("button", { name: "Show every player" })).toBeNull();
  });
});

describe("the Dynasty page's Rookies choice", () => {
  it("shows the players marked as rookies", () => {
    const row = (name: string, rookie?: true) =>
      ({
        playerId: name,
        name,
        position: "WR",
        ...(rookie ? { rookie } : {}),
      }) as unknown as Parameters<typeof filterPlayers>[0][number];
    const found = filterPlayers([row("Old"), row("New", true)], "", "Rookies");
    expect(found.map((p) => p.name)).toEqual(["New"]);
  });
});
