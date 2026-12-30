/** An auction league's tier list talks about money, with the cheat sheet's prices (#1541). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import { loadPrices } from "../src/board/prices";
import { priceGaps } from "../src/board/model";
import { priceText, rowsOf } from "../src/cheatsheet/sheet";
import type { BoardOut, BoardPlayer, Sheet } from "../src/core/api.gen";
import { DEFAULT_SETUP, saveSetup, sheetSettings } from "../src/site/league-setup";
import type { TextStore } from "../src/dashboard/remembered";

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

const player = (n: number, extra: Partial<BoardPlayer> = {}): BoardPlayer => ({
  playerId: `${n}`,
  name: `Player ${n}`,
  position: "RB",
  team: "KC",
  points: 300 - n,
  value: 100 - n,
  valueRank: n,
  overallTier: 1,
  positionTier: 1,
  adp: n,
  adpGap: 20,
  label: "sleeper",
  adpChange: n === 1 ? 4 : null,
  injury: null,
  bye: null,
  ...extra,
});

const BOARD: BoardOut = {
  season: "2027",
  standsInFor: null,
  picksFrom: "sleeper",
  unread: false,
  source: "madeup",
  teams: 10,
  ppr: 1,
  passTd: 4,
  superflex: false,
  listField: "adp_ppr",
  adpSeason: null,
  researchUsed: false,
  adpDays: 7,
  historyDays: 8,
  replacement: { RB: 150 },
  players: [1, 2, 3].map((n) => player(n)),
};

const sheetRow = (id: string, price: number | null, bidUpTo: number | null) => ({
  playerId: id,
  name: `Player ${id}`,
  position: "RB" as const,
  nflTeam: "KC",
  value: 10,
  points: 200,
  price,
  bidUpTo,
  adp: null,
});

/** Player 1 is worth more than he costs, 2 costs more than he is worth, 3 has no price. */
const sheet = (budget: number): Sheet =>
  ({
    snapshot: {},
    advice: { advice: { auction: { budgetLeft: budget, options: [] } } },
    board: [sheetRow("1", 58, 63), sheetRow("2", 30, 12), sheetRow("3", null, null)],
  }) as unknown as Sheet;

interface Options {
  readonly auction?: boolean;
  readonly budget?: number;
  readonly prices?: "ok" | "fail" | "never";
  /** A device that has been here before. */
  readonly store?: Store;
}

function open(options: Options = {}) {
  const { auction = true, budget = 200, prices = "ok" } = options;
  const store = options.store ?? new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
  saveSetup(store, { ...DEFAULT_SETUP, teams: 10, auction, budget });
  const asked: { url: string; body: unknown }[] = [];
  const fetch = (url: string, init: { body?: string }) => {
    const answer = (status: number, body: unknown) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (url.endsWith("/api/v1/sheet?own_calls=true")) {
      asked.push({ url, body: JSON.parse(init.body ?? "null") });
      if (prices === "never") return new Promise<never>(() => undefined);
      return prices === "fail" ? answer(422, { detail: "no" }) : answer(200, sheet(budget));
    }
    return answer(200, url.includes("/notes") ? [] : BOARD);
  };
  render(<BoardApp serverUrl="https://x.test" storage={store} fetch={fetch} />);
  return { store, asked };
}

const tab = (name: string) => screen.queryByRole("button", { name });

describe("the tier list in an auction", () => {
  it("shows the cheat sheet's two prices, and no picks", async () => {
    const { store, asked } = open();
    await screen.findByText("likely price $58, worth up to $63");
    screen.getByText("$58");
    screen.getByText("up to $63");
    // Never less to bid than he costs, and a player with no price goes for $1.
    screen.getByText("likely price $30");
    screen.getByText("likely price $1");
    // Our value moves to the small line.
    screen.getByText("value 99");
    screen.getByText("Prices for 10 teams with $200 each.");
    expect(document.body.textContent).not.toMatch(/pick 1\.0|than we rank him|Bargain$/);
    // Asked for as the cheat sheet asks.
    const setup = JSON.parse(store.getItem("ontheclock.setup.v1") ?? "null") as never;
    expect(asked[0]?.body).toEqual({ ...sheetSettings(setup), slot: 1 });
  });

  it("has the same prices as the cheat sheet", async () => {
    const served = sheet(200);
    const found = await loadPrices(
      () => Promise.resolve({ status: 200, json: () => Promise.resolve(served) }),
      "https://x.test",
      "league-token-0123456789",
      sheetSettings({ ...DEFAULT_SETUP, auction: true }),
    );
    for (const row of rowsOf(served.advice, served.board)) {
      expect(found?.by.get(row.id)?.text).toBe(
        row.price === null ? undefined : priceText(row.price, row.bidUpTo),
      );
    }
  });

  it("says the budget the prices were made for", async () => {
    open({ budget: 300 });
    await screen.findByText("Prices for 10 teams with $300 each.");
  });

  it("shows the list while the prices are on their way", async () => {
    open({ prices: "never" });
    await screen.findByText("Player 1");
    expect(screen.getAllByText("…")).toHaveLength(3);
    screen.getByText("Prices for 10 teams with $200 each.");
    // The tab is there from the start, so nothing is pushed aside later.
    fireEvent.click(screen.getByRole("button", { name: "Bargains" }));
    screen.getByText("Prices are on their way.");
  });

  it("shows the last prices at once while new ones are read", async () => {
    const { store } = open();
    await screen.findByText("$58");
    await waitFor(() => expect([...store.data.values()].join()).toContain("auction-prices"));
    cleanup();
    open({ prices: "never", store });
    await screen.findByText("$58");
    expect(screen.queryByText("…")).toBeNull();
  });

  it("doesn't use prices kept for another budget", async () => {
    const { store } = open();
    await screen.findByText("$58");
    await waitFor(() => expect([...store.data.values()].join()).toContain("auction-prices"));
    cleanup();
    open({ prices: "never", store, budget: 300 });
    await screen.findByText("Player 1");
    expect(screen.queryByText("$58")).toBeNull();
  });

  it("leaves the bargains tab out when the prices can't be read", async () => {
    open({ prices: "fail" });
    await screen.findByText("Prices can't be read right now.");
    screen.getByText("Player 1");
    expect(tab("Bargains")).toBeNull();
    expect(document.body.textContent).not.toMatch(/pick 1\.0/);
  });

  it("compares the two prices for bargains", async () => {
    open();
    await screen.findByText("$58");
    fireEvent.click(screen.getByRole("button", { name: "Bargains" }));
    const bargains = screen.getByRole("region", { name: "Bargains" });
    const over = screen.getByRole("region", { name: "Overpriced" });
    await waitFor(() => expect(bargains.textContent).toContain("Player 1"));
    expect(bargains.textContent).not.toContain("Player 2");
    expect(over.textContent).toContain("Player 2");
    expect(over.textContent).not.toContain("Player 3");
    // No count line to join here: the words stand on their own.
    screen.getByText("Prices for 10 teams with $200 each.");
  });

  it("keeps rising and falling", async () => {
    open();
    await screen.findByText("$58");
    expect(screen.getByText(/Up 4 places/)).toBeTruthy();
  });
});

describe("a snake league's tier list", () => {
  it("still talks about picks and asks for no prices", async () => {
    const { asked } = open({ auction: false });
    await screen.findByText("Player 1");
    expect(document.body.textContent).toContain("pick 1.01");
    expect(screen.queryByText(/^Prices/)).toBeNull();
    expect(tab("Bargains")).not.toBeNull();
    expect(asked).toEqual([]);
  });
});

describe("priceGaps", () => {
  it("puts the biggest difference first and leaves out even and unknown ones", () => {
    const by = new Map([
      ["1", { price: 10, bidUpTo: 12 }],
      ["2", { price: 10, bidUpTo: 20 }],
      ["3", { price: 10, bidUpTo: 10 }],
    ]);
    const found = priceGaps(
      [1, 2, 3, 4].map((n) => player(n)),
      (p) => by.get(p.playerId),
    );
    expect(found.sleepers.map((p) => p.playerId)).toEqual(["2", "1"]);
    expect(found.overvalued).toEqual([]);
  });
});
