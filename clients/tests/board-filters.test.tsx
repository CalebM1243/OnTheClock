import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import {
  clubsOf,
  countOn,
  filtered,
  foundWords,
  NO_FILTERS,
  type Filters,
} from "../src/board/filters";
import type { BoardFetch } from "../src/board/load";
import { nothingWords } from "../src/board/use-filter";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";

// The sheet is a script of its own: here before a test presses the chip.
beforeAll(async () => void (await import("../src/board/FilterSheet")));
beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.open = false;
  };
});
afterEach(cleanup);

function player(n: number, extra: Partial<BoardPlayer> = {}): BoardPlayer {
  return {
    playerId: `sleeper:${n}`,
    name: `Made Up${n}`,
    position: n % 2 === 0 ? "RB" : "WR",
    team: n < 3 ? "KC" : "BUF",
    points: 300 - n,
    value: 100 - n,
    valueRank: n,
    overallTier: n <= 2 ? 1 : n <= 4 ? 2 : 3,
    positionTier: 1,
    adp: n,
    adpGap: 0,
    bye: null,
    label: null,
    adpChange: null,
    injury: null,
    ...extra,
  };
}

const PLAYERS = [
  player(1, { adpChange: 5 }),
  player(2, { rookie: true, injury: "Questionable" }),
  player(3, { adpChange: -4 }),
  player(4),
  player(5, { rookie: true }),
  player(6, { team: null }),
];

const from = {
  tagOf: (id: string) => (id === "sleeper:1" ? ("target" as const) : null),
  days: 7,
};
const pass = (change: Partial<Filters>): string[] =>
  filtered(PLAYERS, { ...NO_FILTERS, ...change }, from).map((p) => p.playerId.slice(8));

describe("the Board's filters", () => {
  it("passes each choice by itself", () => {
    expect(pass({})).toEqual(["1", "2", "3", "4", "5", "6"]);
    expect(pass({ rookies: true })).toEqual(["2", "5"]);
    expect(pass({ club: "KC" })).toEqual(["1", "2"]);
    expect(pass({ tags: ["target"] })).toEqual(["1"]);
    expect(pass({ tags: ["none"] })).toEqual(["2", "3", "4", "5", "6"]);
    expect(pass({ tags: ["target", "none"] })).toHaveLength(6);
    expect(pass({ hurt: "only" })).toEqual(["2"]);
    expect(pass({ hurt: "hide" })).toEqual(["1", "3", "4", "5", "6"]);
    expect(pass({ up: true })).toEqual(["1"]);
    expect(pass({ down: true })).toEqual(["3"]);
    expect(pass({ up: true, down: true })).toEqual(["1", "3"]);
  });

  it("passes two together, counts the questions answered, and says what it found", () => {
    expect(pass({ rookies: true, hurt: "hide" })).toEqual(["5"]);
    expect(countOn(NO_FILTERS)).toBe(0);
    expect(countOn({ ...NO_FILTERS, rookies: true, tags: ["target", "watch"] })).toBe(2);
    expect(foundWords(14, { ...NO_FILTERS, rookies: true })).toBe("14 rookies.");
    expect(foundWords(1, { ...NO_FILTERS, club: "KC" })).toBe("1 player.");
    expect(clubsOf(PLAYERS)).toEqual(["BUF", "KC"]);
  });

  it("says whether the filter or the search left nobody", () => {
    expect(nothingWords("", 0, NO_FILTERS)).toBe("No player here passes the filter.");
    expect(nothingWords("made", 2, NO_FILTERS)).toBe(
      "“made” finds 2, but the filter leaves them out.",
    );
  });
});

const BOARD: BoardOut = {
  season: "2027",
  standsInFor: null,
  picksFrom: "sleeper",
  adpSeason: null,
  unread: false,
  source: "madeup",
  teams: 12,
  ppr: 1,
  passTd: 4,
  superflex: false,
  listField: "adp_ppr",
  researchUsed: false,
  adpDays: 7,
  historyDays: 8,
  replacement: { RB: 150 },
  players: PLAYERS,
};

const memory = () => {
  const items = new Map<string, string>();
  return {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
    removeItem: (key: string) => void items.delete(key),
  };
};

async function open(board: BoardOut = BOARD): Promise<void> {
  const serve: BoardFetch = (url) =>
    Promise.resolve({
      status: 200,
      json: () => Promise.resolve(url.endsWith("/api/v1/board/notes") ? [] : board),
    });
  render(<BoardApp serverUrl="https://otc.example" storage={memory()} fetch={serve} />);
  await screen.findByText("Overall tiers");
}

const shown = (): string[] =>
  screen
    .queryAllByRole("button", { name: /player details$/ })
    .map((b) => (b.getAttribute("data-player") ?? "").slice(8));

const sheet = async () => {
  fireEvent.click(screen.getByRole("button", { name: /^Filter/ }));
  return within(await screen.findByRole("dialog", { name: "Filter players" }));
};

describe("the Filter chip", () => {
  it("shows the rookies in their tiers in two taps, and Clear brings everyone back", async () => {
    await open();
    const box = await sheet();
    fireEvent.click(box.getByLabelText("Rookies only"));
    await waitFor(() => expect(shown()).toEqual(["2", "5"]));
    expect(box.getByRole("status").textContent).toBe("2 rookies.");
    expect(screen.getByRole("button", { name: "Filter, 1" })).toBeTruthy();
    // Tiers 1 and 3 keep their numbers; the empty tier 2 is left out.
    expect([...document.querySelectorAll(".otb-tier-badge")].map((b) => b.textContent)).toEqual([
      "Tier 1",
      "Tier 3",
    ]);
    fireEvent.click(box.getByRole("button", { name: "Show 2 rookies" }));
    fireEvent.click(await screen.findByRole("button", { name: "Clear" }));
    expect(shown()).toHaveLength(6);
  });

  it("works with a position and a search, and says which left nobody", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    const box = await sheet();
    fireEvent.click(box.getByLabelText("Rookies only"));
    await waitFor(() => expect(shown()).toEqual(["2"]));
    fireEvent.click(box.getByRole("button", { name: "Close" }));
    fireEvent.input(screen.getByPlaceholderText("Find a player or team"), {
      target: { value: "Up4" },
    });
    expect(await screen.findByText(/but the filter leaves him out/)).toBeTruthy();
    fireEvent.input(screen.getByPlaceholderText("Find a player or team"), {
      target: { value: "nobody" },
    });
    expect(await screen.findByText(/Check the spelling/)).toBeTruthy();
  });

  it("asks nothing about rookies where the list marks none", async () => {
    await open({ ...BOARD, players: [player(1), player(2)], adpDays: null });
    const box = await sheet();
    expect(box.queryByLabelText("Rookies only")).toBeNull();
    expect(box.queryByLabelText("Moving up")).toBeNull();
  });
});
