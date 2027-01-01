// The Board's positions side by side (issue #2954).
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { columnOrder, FIRST } from "../src/board/SideBySide";
import { KindStore, SIDE_WIDE } from "../src/board/ChartChoice";
import { AuctionContext, KeptContext, RookiesContext, TiersView } from "../src/board/views";
import type { BoardOut, BoardPlayer, NoteOut } from "../src/core/api.gen";
import { StarContext } from "../src/ui/tags";

const wide = window.matchMedia;
afterEach(() => {
  cleanup();
  window.matchMedia = wide;
});

/** A window that matches (or not) the width the columns need. */
function screenIs(fits: boolean): void {
  window.matchMedia = ((query: string) => ({
    matches: fits && query === SIDE_WIDE,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  })) as unknown as typeof window.matchMedia;
}

const player = (n: number, position: string, extra: Partial<BoardPlayer> = {}): BoardPlayer => ({
  playerId: `sleeper:${n}`,
  name: `Player ${n}`,
  position,
  team: "KC",
  points: 300 - n,
  value: 200 - n,
  valueRank: n,
  overallTier: 1,
  positionTier: 1,
  adp: n,
  adpGap: 0,
  label: null,
  adpChange: null,
  injury: null,
  bye: 9,
  ...extra,
});

const PLAYERS = [
  player(1, "QB"),
  player(2, "RB"),
  player(3, "WR"),
  player(4, "TE"),
  player(5, "K"),
  player(6, "DEF"),
  player(7, "RB", { positionTier: 0, injury: "IR", overallTier: 0 }),
  player(8, "RB", { positionTier: 2 }),
];

const boardOf = (players: readonly BoardPlayer[]) =>
  ({
    season: "2027",
    standsInFor: null,
    picksFrom: "sleeper",
    unread: false,
    teams: 12,
    players,
    adpDays: null,
    historyDays: 0,
    researchUsed: false,
  }) as unknown as BoardOut;

const notes = (tags: Record<string, NoteOut["tag"]> = {}) =>
  ({
    byId: new Map(
      Object.entries(tags).map(([playerId, tag]) => [playerId, { playerId, tag, note: "" }]),
    ),
    save: () => Promise.resolve(true),
  }) as never;

/** A store that remembers "side" was chosen. */
const chosen = (value: string | null = "side") => {
  const kept = new Map(value === null ? [] : [["ontheclock.board.side.v1", value]]);
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, next: string) => void kept.set(key, next),
  };
};

const show = (players = PLAYERS, store = chosen(), tags = {}) =>
  render(
    <KindStore.Provider value={store}>
      <TiersView board={boardOf(players)} notes={notes(tags)} />
    </KindStore.Provider>,
  );

const column = (name: RegExp) => screen.findByRole("list", { name });
const names = (list: Element) =>
  [...list.querySelectorAll(".otb-side-name")].map((e) => e.textContent);

describe("side by side", () => {
  it("is offered on a wide screen, starts off and is remembered", async () => {
    screenIs(true);
    const store = chosen(null);
    const { container } = show(PLAYERS, store);
    expect(screen.getByRole("button", { name: "List" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Side by side" }));
    await column(/Quarterbacks/);
    expect(store.getItem("ontheclock.board.side.v1")).toBe("side");
    expect(container.querySelector(".otb-row")).toBeNull();
  });

  it("is not offered under 1100 px", () => {
    screenIs(false);
    const { container } = show();
    expect(screen.queryByRole("button", { name: "Side by side" })).toBeNull();
    expect(container.querySelector(".otb-row")).not.toBeNull();
  });

  it("is not offered with defenders in the league, which the columns can't hold", () => {
    screenIs(true);
    const { container } = show([...PLAYERS, player(9, "LB")]);
    expect(screen.queryByRole("button", { name: "Side by side" })).toBeNull();
    expect(container.querySelector(".otb-row")).not.toBeNull();
  });

  it("puts every player in exactly one column, the hurt last with tiers marked", async () => {
    screenIs(true);
    const { container } = show();
    const backs = await column(/Running backs 3/);
    expect(names(backs)).toEqual(["Player 2", "Player 8", "Player 7"]);
    expect([...backs.querySelectorAll(".otb-side-tier")].map((e) => e.textContent)).toEqual([
      "Tier 1",
      "Tier 2",
      "Hurt",
    ]);
    expect(names(container).sort()).toEqual(PLAYERS.map((p) => p.name).sort());
    expect(within(backs).getAllByRole("listitem")).toHaveLength(3);
  });

  it("has columns only for positions that have somebody", async () => {
    screenIs(true);
    const { container } = render(
      <KindStore.Provider value={chosen()}>
        <RookiesContext.Provider value={true}>
          <TiersView board={boardOf([player(1, "RB"), player(2, "WR")])} notes={notes()} />
        </RookiesContext.Provider>
      </KindStore.Provider>,
    );
    await column(/Running backs/);
    expect(container.querySelectorAll(".otb-side-col")).toHaveLength(2);
    expect(container.querySelector(".otb-side-last")).toBeNull();
  });

  it("keeps the columns through a search", async () => {
    screenIs(true);
    const { container } = show();
    await column(/Quarterbacks/);
    fireEvent.input(screen.getByRole("searchbox"), { target: { value: "Player 2" } });
    expect(names(container)).toEqual(["Player 2"]);
    expect(container.querySelectorAll(".otb-side-col")).toHaveLength(6);
  });

  it("shows 30 of a column, then all", async () => {
    screenIs(true);
    const many = Array.from({ length: FIRST + 5 }, (_, i) => player(i + 1, "WR"));
    const { container } = show(many);
    await column(/Wide receivers 35/);
    expect(names(container)).toHaveLength(FIRST);
    fireEvent.click(screen.getByRole("button", { name: "Show all 35" }));
    expect(names(container)).toHaveLength(35);
  });

  it("stars a player, says his tag, and marks a kept one and an auction's price", async () => {
    screenIs(true);
    const starred: [string, boolean][] = [];
    const prices = {
      by: new Map([["2", { text: "$41", price: 41, bidUpTo: 41 }]]),
      budget: 200,
      priced: [],
    };
    render(
      <KindStore.Provider value={chosen()}>
        <StarContext.Provider value={(id, on) => (starred.push([id, on]), Promise.resolve(true))}>
          <AuctionContext.Provider value={{ prices, failed: false, words: "" }}>
            <KeptContext.Provider value={new Set(["1"])}>
              <TiersView board={boardOf(PLAYERS)} notes={notes({ "sleeper:3": "avoid" })} />
            </KeptContext.Provider>
          </AuctionContext.Provider>
        </StarContext.Provider>
      </KindStore.Provider>,
    );
    await column(/Quarterbacks/);
    fireEvent.click(screen.getByRole("button", { name: "Player 2 on my list" }));
    await waitFor(() => expect(starred).toEqual([["sleeper:2", true]]));
    expect(screen.getByText("Avoid")).toBeTruthy();
    expect(screen.getByText("Kept")).toBeTruthy();
    expect(screen.getByText("$41")).toBeTruthy();
  });

  it("orders a column's hurt players after the tiered", () => {
    const hurt = player(1, "RB", { positionTier: 0 });
    const fit = player(2, "RB");
    expect(columnOrder([hurt, fit])).toEqual([fit, hurt]);
  });
});
