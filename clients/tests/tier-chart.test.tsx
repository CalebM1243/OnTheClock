import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import type { BoardFetch } from "../src/board/load";
import { biggestDrop, chartOf, CHART_ROWS } from "../src/board/tier-chart";
import { chartWords, dropWords } from "../src/board/TierChart";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";
import { tierCard } from "../src/share/tier-card";

afterEach(cleanup);

function player(n: number, extra: Partial<BoardPlayer> = {}): BoardPlayer {
  return {
    playerId: `sleeper:${n}`,
    name: `Made Up${n}`,
    position: "RB",
    team: "KC",
    points: 300 - 10 * n,
    value: 100 - 10 * n,
    valueRank: n,
    overallTier: 1,
    positionTier: n <= 2 ? 1 : 2,
    adp: n,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
    bye: null,
    ...extra,
  };
}

const about = { position: "RB", kept: () => false } as const;
const rowsOf = (players: readonly BoardPlayer[], more: object = {}) =>
  chartOf(players, { ...about, ...more }).tiers.flatMap((t) => t.rows);

describe("the tier chart's numbers", () => {
  it("names the widest drop, the first of equal ones, in the numbers as written", () => {
    const points = (p: BoardPlayer) => p.points;
    const list = [100, 90, 71.4, 52].map((n, i) => player(i + 1, { points: n }));
    expect(biggestDrop(list, points)).toEqual({ after: list[1], points: 19 });
    const tied = [100, 80, 60].map((n, i) => player(i + 1, { points: n }));
    expect(biggestDrop(tied, points)?.after).toBe(tied[0]);
    expect(biggestDrop(list.slice(0, 1), points)).toBeNull();
    expect(biggestDrop([], points)).toBeNull();
    const level = [player(1, { points: 50.2 }), player(2, { points: 50 })];
    expect(biggestDrop(level, points)).toBeNull();
  });

  it("draws one tier, and fewer than five players", () => {
    const chart = chartOf([player(1), player(2)], about);
    expect(chart.tiers.map((t) => [t.number, t.rows.length])).toEqual([[1, 2]]);
    expect(chart.drop?.points).toBe(10);
    expect(rowsOf([player(1)])[0]?.dot).toBe(97);
  });

  it("uses value for the dots where points rank them differently", () => {
    const players = [player(1, { points: 200 }), player(2, { points: 240 })];
    const chart = chartOf(players, about);
    expect(chart.by).toBe("value");
    expect(chart.tiers[0]?.rows.map((r) => r.amount)).toEqual([90, 80]);
    expect(chartWords("value", false)).toContain("Dots show value");
    expect(chartOf([player(1), player(2)], about).by).toBe("points");
  });

  it("puts a line where the usual pick would put him, and none without one", () => {
    const players = [player(1, { adp: 9 }), player(2, { adp: 3 }), player(3, { adp: null })];
    const [first, second, third] = rowsOf(players);
    // Taken second, so his line stands at the second best dot, and the other way round.
    expect(first?.mark).toBe(second?.dot);
    expect(second?.mark).toBe(first?.dot);
    expect([first?.cost, second?.cost, third?.cost]).toEqual(["pick 9", "pick 3", ""]);
    expect(third?.mark).toBeNull();
  });

  it("shows prices in an auction, and no line for a kept player", () => {
    const price = new Map([
      ["sleeper:1", 12],
      ["sleeper:2", 40],
    ]);
    const priced = rowsOf([player(1), player(2)], {
      priceOf: (p: BoardPlayer) => price.get(p.playerId),
    });
    expect(priced.map((r) => r.cost)).toEqual(["$12", "$40"]);
    expect(priced[1]?.mark).toBe(priced[0]?.dot);
    const kept = rowsOf([player(1), player(2)], {
      kept: (p: BoardPlayer) => p.playerId === "sleeper:1",
    });
    expect(kept[0]).toMatchObject({ cost: "Kept", mark: null });
  });

  it("draws 40 and counts the rest, and those injured without a tier", () => {
    const many = Array.from({ length: 45 }, (_, i) => player(i + 1));
    const hurt = player(99, { positionTier: 0, injury: "IR" });
    const chart = chartOf([...many, hurt], about);
    expect(rowsOf([...many, hurt])).toHaveLength(CHART_ROWS);
    expect(chart).toMatchObject({ more: 5, left: 1 });
    expect(chartOf([hurt], about)).toMatchObject({ tiers: [], drop: null, left: 1 });
  });

  it("says the drop in words", () => {
    expect(dropWords({ after: player(1), points: 19 })).toBe(
      "Biggest drop: after Made Up1, 19 points.",
    );
    expect(dropWords({ after: player(1), points: 1 })).toContain("1 point.");
  });

  it("makes a picture with no league in it", () => {
    const chart = chartOf([player(1), player(2), player(3)], about);
    const card = tierCard({ chart, position: "RB", season: "2027" });
    expect(card.fileName).toBe("handcuff-rb-tiers.png");
    expect(card.alt).toBe("RB tiers: 3 players by projected points, in 2 tiers.");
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
    expect(written).toContain("M. Up1");
    expect(written).toContain("2027 · projected points");
  });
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
  players: [player(1), player(2), player(3, { position: "WR", positionTier: 1 }), player(4)],
};

const serve: BoardFetch = (url) =>
  Promise.resolve({
    status: 200,
    json: () => Promise.resolve(url.endsWith("/api/v1/board/notes") ? [] : BOARD),
  });

const memory = () => {
  const items = new Map<string, string>();
  return {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
    removeItem: (key: string) => void items.delete(key),
  };
};

const names = (): string[] =>
  screen
    .getAllByRole("button", { name: /player details$/ })
    .map((b) => b.getAttribute("data-player") ?? "");

describe("the Board's Chart", () => {
  const open = async (storage = memory()) => {
    const view = render(
      <BoardApp serverUrl="https://otc.example" storage={storage} fetch={serve} />,
    );
    await screen.findByText("Overall tiers");
    return view;
  };

  it("is offered for one position, and keeps the list's players and order", async () => {
    await open();
    expect(screen.queryByRole("group", { name: "Show tiers as" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    const listed = names();
    const kinds = screen.getByRole("group", { name: "Show tiers as" });
    fireEvent.click(within(kinds).getByRole("button", { name: "Chart" }));
    await screen.findByText(/Dots show projected points/);
    expect(names()).toEqual(listed);
    const drop = document.querySelector<HTMLElement>(".otb-chart-drop");
    expect(drop?.textContent).toBe("Biggest drop: after Made Up2, 20 points.");
    // His name in the sentence opens him, like every player's name.
    expect(within(drop as HTMLElement).getByRole("button", { name: /Made Up2/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save as a picture" })).toBeTruthy();
  });

  it("is remembered on the next visit", async () => {
    const storage = memory();
    const first = await open(storage);
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    fireEvent.click(screen.getByRole("button", { name: "Chart" }));
    first.unmount();
    sessionStorage.clear(); // a new visit: only the chart is remembered
    await open(storage);
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    await screen.findByText(/Dots show projected points/);
  });
});
