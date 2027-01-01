import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { NflPlayoffsOut, PlayoffGameOut, PlayoffMyPlayersOut } from "../src/core/api.gen";
import { BracketApp } from "../src/nflplayoffs/BracketApp";
import type { BracketFetch } from "../src/nflplayoffs/load";
import {
  alive,
  askAgainIn,
  columns,
  keyOf,
  LIVE_MS,
  stillIn,
  WAITING,
} from "../src/nflplayoffs/words";
import answer from "./fixtures/nfl-playoffs.json";

afterEach(cleanup);

/** Last season, as the server answers it (`test_nfl_playoffs.py` writes it). */
const OVER = answer as NflPlayoffsOut;

/** The same season in the middle of its second round. */
function midway(): NflPlayoffsOut {
  const [first, second, third, last] = OVER.rounds as [
    NflPlayoffsOut["rounds"][number],
    NflPlayoffsOut["rounds"][number],
    NflPlayoffsOut["rounds"][number],
    NflPlayoffsOut["rounds"][number],
  ];
  const games = second.games.map((g, n) =>
    n === 0
      ? g
      : {
          ...g,
          state: "before" as const,
          winner: null,
          awayScore: null,
          homeScore: null,
          players: [],
        },
  );
  return {
    ...OVER,
    status: "open",
    champion: null,
    current: 1,
    rounds: [
      first,
      { ...second, games },
      { ...third, games: [], toBeDecided: 2 },
      { ...last, games: [], toBeDecided: 1 },
    ],
  };
}

const MINE: PlayoffMyPlayersOut = {
  failed: false,
  players: [
    { name: "Sam Sample Jr.", position: "WR", team: "SEA", leagues: ["Made-up league"] },
    { name: "Pat Gone", position: "RB", team: "GB", leagues: ["Made-up league"] },
  ],
};

class Store {
  readonly data = new Map<string, string>([["ontheclock.dashboard.v1", '{"token":"k"}']]);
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

const answering =
  (bracket: unknown, mine: unknown = { players: [], failed: false }, status = 200): BracketFetch =>
  (url) =>
    Promise.resolve({
      status,
      json: () => Promise.resolve(url.includes("/mine") ? mine : bracket),
    });

const draw = (fetch: BracketFetch) =>
  render(<BracketApp serverUrl="https://x.test" storage={new Store()} fetch={fetch} />);

describe("the NFL playoffs page", () => {
  it("lays both conferences out to the Super Bowl in the middle", async () => {
    draw(answering(OVER));
    await screen.findByText(/won the 2025 Super Bowl/);
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual([
      "AFC wild card",
      "AFC divisional",
      "AFC championship",
      "Super Bowl",
      "NFC championship",
      "NFC divisional",
      "NFC wild card",
    ]);
    expect(screen.getByText("Week off: DEN")).toBeTruthy();
    expect(screen.getByText("Week off: SEA")).toBeTruthy();
  });

  it("opens a game to its best players", async () => {
    draw(answering(OVER));
    await screen.findByText(/won the 2025 Super Bowl/);
    const final = screen.getByRole("heading", { name: "Super Bowl" }).parentElement!;
    const game = within(final).getByRole("button");
    expect(game.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(game);
    expect(within(final).getAllByRole("listitem").length).toBe(1 + 8);
  });

  it("opens on the round being played and switches", async () => {
    draw(answering(midway()));
    const second = await screen.findByRole("button", { name: "Divisional" });
    expect(second.getAttribute("aria-pressed")).toBe("true");
    const shown = () =>
      [...document.querySelectorAll(".nb-col[data-shown] h2")].map((h) => h.textContent);
    expect(shown()).toEqual(["AFC divisional", "NFC divisional"]);
    expect(screen.getAllByText("To be decided").length).toBe(3);
    fireEvent.click(screen.getByRole("button", { name: "Super Bowl" }));
    expect(shown()).toEqual(["Super Bowl"]);
  });

  it("marks your players and counts those still in it", async () => {
    draw(answering(midway(), MINE));
    await screen.findByText("1 of your players is still in it.");
    expect(screen.getAllByText(/1 yours/).length).toBeGreaterThan(0);
  });

  it("says when some of your leagues are missing", async () => {
    draw(answering(midway(), { ...MINE, failed: true }));
    await screen.findByText(/players may be missing/);
  });

  it("waits for the bracket", async () => {
    draw(answering({ ...OVER, status: "waiting", rounds: [] }));
    await screen.findByText(WAITING);
  });

  it("says when it can't be read", async () => {
    draw(answering(null, null, 503));
    await screen.findByRole("button", { name: /try again/i });
  });
});

describe("the bracket's sums", () => {
  it("counts the clubs left", () => {
    expect([...alive(OVER)]).toEqual(["SEA"]);
    expect(alive(midway()).size).toBe(7);
    expect(stillIn(OVER, [])).toBe("None of your players is still in it.");
  });

  it("knows one player under two spellings", () => {
    const a = keyOf({ name: "Sam Sample Jr.", position: "WR", team: "SEA" });
    expect(keyOf({ name: "Sam Sample", position: "WR", team: "SEA" })).toBe(a);
    expect(keyOf({ name: "Seattle Seahawks", position: "DEF", team: "SEA" })).toBe("DEF SEA");
  });

  it("has nothing to draw with no rounds", () => {
    expect(columns([])).toEqual([]);
  });

  it("asks again soon only while a game is on or due", () => {
    expect(askAgainIn(OVER, Date.now())).toBeGreaterThan(LIVE_MS);
    const on = midway();
    const games = on.rounds[1]!.games as PlayoffGameOut[];
    games[1] = { ...games[1]!, state: "on" };
    expect(askAgainIn(on, Date.now())).toBe(LIVE_MS);
  });
});
