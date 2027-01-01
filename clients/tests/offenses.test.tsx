/** The page on how offenses play (`/app/offenses/`). Made-up figures only. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { FiguresOut, OffenseOut, OffensesOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import * as words from "../src/offenses/figures";
import { OffensesApp, sorted } from "../src/offenses/OffensesApp";
import { HEIGHT, place, RADIUS, WIDTH } from "../src/offenses/place";
import { forgetAccountProbe } from "../src/site/account-probe";

const TOKEN = "otc_account-token-0123456789";

const figures = (changes: Partial<FiguresOut> = {}): FiguresOut => ({
  games: 10,
  plays: 62,
  pace: 30,
  passShare: 55,
  overExpected: 1.5,
  points: 21,
  sacks: 2,
  wrShare: 60,
  teShare: 22,
  rbShare: 18,
  firstBackShare: 50,
  ...changes,
});

const team = (code: string, points: number, changes: Partial<OffenseOut> = {}): OffenseOut => ({
  team: code,
  season: figures({ points }),
  recent: figures({ points: points + 1 }),
  lastSeason: figures({ points: 17 }),
  sentence: null,
  ...changes,
});

const FOUND: OffensesOut = {
  season: 2026,
  through: 10,
  lastSeason: 2025,
  teams: [team("ARI", 20), team("BUF", 30, { sentence: "Scores the most points a game." })],
};

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function server(found: unknown, status = 200): LeagueFetch {
  return () => Promise.resolve(new Response(JSON.stringify(found), { status }));
}

const show = (fetch: LeagueFetch): void => {
  render(<OffensesApp serverUrl="https://example.test" storage={new Store()} fetch={fetch} />);
};

const teams = (): string[] =>
  screen.getAllByRole("rowheader").map((cell) => cell.textContent ?? "");

beforeEach(forgetAccountProbe);
afterEach(cleanup);

describe("how offenses play", () => {
  it("sorts by a column, with no number at the end", () => {
    const rows = [team("ARI", 20), team("BUF", 30), team("CAR", 25)];
    const none = team("DAL", 0, { season: figures({ pace: null }) });
    expect(sorted(rows, false, { key: "points", down: true }).map((r) => r.team)).toEqual([
      "BUF",
      "CAR",
      "ARI",
    ]);
    const paced = sorted([none, ...rows], false, { key: "pace", down: false });
    expect(paced[paced.length - 1]?.team).toBe("DAL");
  });

  it("moves logos apart and keeps them on the chart", () => {
    const same = Array.from({ length: 8 }, (_, n) => ({
      team: `T${n}`,
      pace: 30 + (n % 2) * 0.01,
      passShare: 55,
    }));
    const placed = place(same);
    for (const [i, a] of placed.entries()) {
      expect(a.x).toBeGreaterThanOrEqual(RADIUS);
      expect(a.x).toBeLessThanOrEqual(WIDTH - RADIUS);
      expect(a.y).toBeLessThanOrEqual(HEIGHT - RADIUS);
      for (const b of placed.slice(i + 1))
        expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(RADIUS);
    }
  });

  it("shows the table with last season beside it, and a team's card", async () => {
    show(server(FOUND));
    const table = await screen.findByRole("table");
    expect(teams()).toEqual(["ARI", "BUF"]);
    fireEvent.click(within(table).getByRole("button", { name: "Points" }));
    expect(teams()).toEqual(["BUF", "ARI"]);
    expect(screen.getByText("The small number is 2025.")).toBeTruthy();
    fireEvent.click(within(table).getByRole("button", { name: "BUF" }));
    expect(screen.getByText("Scores the most points a game.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Last 4 games" }));
    expect(screen.getByText(words.FEW)).toBeTruthy();
    expect(screen.queryByText("The small number is 2025.")).toBeNull();
  });

  it("says when nothing is counted, and when the server fails", async () => {
    show(server({ season: null, through: null, lastSeason: null, teams: [] }));
    await screen.findByText(words.NOT_YET);
    cleanup();
    show(server({}, 500));
    await screen.findByRole("button", { name: /try again/i });
  });
});
