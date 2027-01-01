import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardFetch } from "../src/board/load";
import type { SeasonValueOut, SeasonValuesOut } from "../src/core/api.gen";
import { loadSeasonValues } from "../src/season-values/load";
import { figure, listed, roundsOf, rowWords } from "../src/season-values/model";
import { FIRST, SeasonValuesApp } from "../src/season-values/SeasonValuesApp";
import { seasonValuesCard, under } from "../src/share/season-values-card";

afterEach(cleanup);

function player(n: number, extra: Partial<SeasonValueOut> = {}): SeasonValueOut {
  return {
    playerId: `sleeper:${n}`,
    name: `Made Up${n}`,
    position: "WR",
    team: "KC",
    pick: 74,
    round: 7,
    pickedRank: 20,
    finishedRank: 3,
    points: 250,
    gave: 130,
    over: 118,
    missed: 0,
    ...extra,
  };
}

const PLAYERS = [
  player(1),
  player(2, { position: "RB", over: -40, round: 1, pick: 2, finishedRank: 21, missed: 9 }),
  player(3, { over: 200, round: 2 }),
  player(4, { pick: null, round: null, pickedRank: null, gave: 49, position: "QB" }),
];

describe("the rows", () => {
  it("say the pick, the finish, the difference and the games missed", () => {
    expect(rowWords(player(1))).toBe(
      "Usually picked 74th. Finished 3rd among receivers. 118 points more than that pick gives.",
    );
    expect(rowWords(PLAYERS[1] as SeasonValueOut)).toBe(
      "Usually picked 2nd. Finished 21st among running backs. 40 points less than that pick gives. Missed 9 games.",
    );
    expect(rowWords(PLAYERS[3] as SeasonValueOut)).toBe(
      "Not usually drafted. Finished 3rd among quarterbacks. 49 points above a free quarterback.",
    );
    expect(rowWords(player(5, { over: 1, missed: 1 }))).toContain("1 point more");
    expect([figure(player(1)), figure(player(2, { over: -40 }))]).toEqual(["+118", "−40"]);
  });

  it("are the furthest from their pick first, by position and round", () => {
    const ids = (tab: "steals" | "busts" | "undrafted", position = "all", round = 0) =>
      listed(PLAYERS, { tab, position: position as "all", round }).map((p) => p.playerId.slice(8));
    expect(ids("steals")).toEqual(["3", "1"]);
    expect(ids("busts")).toEqual(["2"]);
    expect(ids("undrafted")).toEqual(["4"]);
    expect(ids("steals", "all", 7)).toEqual(["1"]);
    expect(ids("steals", "RB")).toEqual([]);
    expect(roundsOf(PLAYERS)).toEqual([1, 2, 7]);
  });
});

const VALUES: SeasonValuesOut = {
  season: "2026",
  weeks: 17,
  teams: 12,
  picksFrom: "sleeper",
  readOn: "2027-01-05",
  players: PLAYERS,
};

const memory = () => {
  const items = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24), slots: {} })],
  ]);
  return {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
    removeItem: (key: string) => void items.delete(key),
  };
};

function serve(values: SeasonValuesOut, asked: string[] = []): BoardFetch {
  return (url) => {
    asked.push(url);
    return Promise.resolve({ status: 200, json: () => Promise.resolve(values) });
  };
}

const app = (fetch: BoardFetch) =>
  render(<SeasonValuesApp serverUrl="https://otc.example" storage={memory()} fetch={fetch} />);

describe("the steals and busts page", () => {
  it("shows the season in its title, the three lists, and asks again for another scoring", async () => {
    const asked: string[] = [];
    app(serve(VALUES, asked));
    await screen.findByRole("heading", { name: "Steals and busts, 2026" });
    await screen.findByText("Made Up3");
    fireEvent.click(screen.getByRole("button", { name: "Busts" }));
    expect(screen.getByText("Made Up2")).toBeTruthy();
    expect(screen.queryByText("Made Up3")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Nobody drafted them" }));
    expect(screen.getByText("Made Up4")).toBeTruthy();
    expect(screen.queryByLabelText("Round")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "K" }));
    expect(screen.getByText(/Try another position/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Scoring"), { target: { value: "std" } });
    // The list and the position stay as chosen while the new numbers are read.
    await screen.findByText(/Try another position/);
    expect(asked.at(-1)).toContain("scoring=std&teams=10");
  });

  it("shows each player's picture, which opens him", async () => {
    app(serve({ ...VALUES, players: [player(1, { playerId: "101", over: 5 })] }));
    await screen.findByText("Made Up1");
    const tap = screen.getByRole("button", { name: "Made Up1, player details" });
    expect(
      tap.querySelector('img[src*="sleepercdn.com/content/nfl/players/thumb/101.jpg"]'),
    ).toBeTruthy();
  });

  it("draws 25 rows until all are asked for", async () => {
    const many = Array.from({ length: 30 }, (_, i) => player(i + 1, { over: 100 - i }));
    app(serve({ ...VALUES, players: many }));
    await screen.findByText("Made Up1");
    expect(screen.getAllByRole("listitem")).toHaveLength(FIRST);
    fireEvent.click(screen.getByRole("button", { name: "Show all 30" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(30);
  });

  it("says when no week has been played", async () => {
    app(serve({ ...VALUES, weeks: 0, players: [] }));
    await screen.findByText(/No weeks of this season/);
  });

  it("says the server is away when it can't read the numbers", async () => {
    const got = await loadSeasonValues(
      () => Promise.resolve({ status: 503, json: () => Promise.resolve(null) }),
      "https://otc.example",
      "k",
      "ppr",
      12,
    );
    expect(got).toMatchObject({ kind: "problem", message: expect.stringContaining("restarting") });
  });
});

describe("the picture", () => {
  it("names the list, the season and the five, with no league in it", () => {
    const shown = { tab: "steals", position: "WR", round: 0 } as const;
    const card = seasonValuesCard({ values: VALUES, shown, players: [player(1)] });
    expect(card.alt).toBe("Steals, 2026 season · WR: Made Up1.");
    expect(card.fileName).toBe("handcuff-steals-2026.png");
    expect(under(player(1))).toBe("Picked 74th, finished 3rd WR");
    expect(under(PLAYERS[3] as SeasonValueOut)).toBe("Not drafted, finished 3rd QB");
    const written: string[] = [];
    const known: Record<string, unknown> = {
      fillText: (text: string) => written.push(text),
      measureText: (text: string) => ({ width: text.length * 10 }),
      createRadialGradient: () => ({ addColorStop: () => undefined }),
    };
    const x = new Proxy(known, {
      get: (own, key: string) => own[key] ?? (() => undefined),
      set: () => true,
    });
    card.draw(x as unknown as CanvasRenderingContext2D);
    expect(written).toContain("Made Up1");
    expect(written).toContain("+118");
  });
});
