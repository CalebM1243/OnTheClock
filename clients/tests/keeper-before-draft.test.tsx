/** A Sleeper keeper league before its draft (#1539): the kept
 * players are told apart on the Board. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";
import { keepingOf, KEEPERS_UNSET } from "../src/league/keeping";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import type { TextStore } from "../src/dashboard/remembered";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";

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

const player = (n: number): BoardPlayer => ({
  playerId: `sleeper:${n}`,
  name: `Player ${n}`,
  position: "RB",
  team: "KC",
  points: 300 - n,
  value: 100 - n,
  valueRank: n,
  overallTier: 1,
  positionTier: 1,
  adp: n,
  adpGap: n <= 3 ? -20 : 0,
  label: n <= 3 ? "overvalued" : null,
  adpChange: null,
  injury: null,
  bye: null,
});

const BOARD: BoardOut = {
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
  players: [1, 2, 3, 4, 5, 6, 7, 8].map(player),
};

const answer = (body: unknown) =>
  Promise.resolve({ status: 200, json: () => Promise.resolve(body) });

describe("a keeper league before its draft", () => {
  it("takes who is kept from a keeper league only", () => {
    expect(keepingOf({ leagueKind: "redraft", kept: ["1"] })).toBeNull();
    expect(keepingOf({ leagueKind: "keeper", kept: null, keepersUnset: true })).toEqual({
      kept: [],
      unset: true,
    });
    expect(keepingOf({ leagueKind: "keeper", kept: ["1", 2, null] })?.kept).toEqual(["1"]);
  });

  async function tierList(format: unknown) {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    saveSetup(store, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: "77", name: "Office" } });
    const fetch = (url: string) =>
      answer(url.endsWith("/format") ? format : url.includes("/notes") ? [] : BOARD);
    render(<BoardApp serverUrl="https://x.test" storage={store} fetch={fetch} />);
    await screen.findByText("Player 8");
  }

  it("marks kept players on the tier list and leaves them in it", async () => {
    await tierList({ leagueKind: "keeper", kept: ["2"] });
    await waitFor(() => expect(screen.getAllByText("Kept")).toHaveLength(1));
    expect(screen.getByText("Player 2").closest("li")?.dataset.kept).toBe("true");
    expect(screen.getByText("Player 1").closest("li")?.dataset.kept).toBeUndefined();
    // The tag stands where the pick did, not on a line of its own (#1593).
    const tag = screen.getByText("Kept");
    expect(tag.closest(".otb-meta")).not.toBeNull();
    expect(screen.getByText("Player 2").closest("li")?.textContent).not.toMatch(/pick /);
    expect(screen.getByText("Player 1").closest("li")?.textContent).toMatch(/pick /);
  });

  it("calls a kept player neither a bargain nor overpriced", async () => {
    await tierList({ leagueKind: "keeper", kept: ["2"] });
    await waitFor(() => expect(screen.getAllByText("Kept")).toHaveLength(1));
    const row = (n: number) => screen.getByText(`Player ${n}`).closest("li")?.textContent;
    expect(row(2)).not.toMatch(/Overpriced/);
    expect(row(3)).toMatch(/Overpriced/);
    fireEvent.click(screen.getByRole("button", { name: "Bargains" }));
    expect(screen.getByText("Player 3")).toBeTruthy();
    expect(screen.queryByText("Player 2")).toBeNull();
  });

  it("keeps the mark in draft order", async () => {
    await tierList({ leagueKind: "keeper", kept: ["2"] });
    await waitFor(() => expect(screen.getAllByText("Kept")).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "In draft order" }));
    expect(screen.getByText("Draft order")).toBeTruthy();
    expect(screen.getByText("Player 2").closest("li")?.dataset.kept).toBe("true");
  });

  it("marks nobody and says so while keepers aren't set", async () => {
    await tierList({ leagueKind: "keeper", kept: null, keepersUnset: true });
    await screen.findByText(KEEPERS_UNSET);
    expect(screen.queryByText("Kept")).toBeNull();
  });
});
