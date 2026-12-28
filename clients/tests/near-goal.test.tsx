/** The page on chances near the goal line (`/app/near-the-goal/`). Made-up players only. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { NearGoalOut, NearGoalRow, ZoneOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { NearGoalApp, ranked, SHOWN } from "../src/near-the-goal/NearGoalApp";
import * as words from "../src/near-the-goal/words";
import { forgetAccountProbe } from "../src/site/account-probe";

const TOKEN = "otc_account-token-0123456789";

const zone = (carries: number, targets = 0, club = 10): ZoneOut => ({
  carries,
  targets,
  catches: targets,
  touchdowns: 1,
  club,
});

const row = (name: string, changes: Partial<NearGoalRow> = {}): NearGoalRow => ({
  playerId: name,
  espnId: null,
  name,
  position: "RB",
  team: "SEA",
  inside20: zone(5),
  inside10: zone(3),
  inside5: zone(1),
  ...changes,
});

const FOUND: NearGoalOut = {
  season: 2026,
  through: 12,
  rows: [
    row("Ann Back"),
    row("Quin Passer", { position: "QB", inside20: zone(2), inside5: zone(2, 0, 4) }),
    row("Wes Out", { position: "WR", inside20: zone(0, 8), inside5: zone(0) }),
  ],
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

const asked: string[] = [];

function server(found: unknown, status = 200): LeagueFetch {
  return (url) => {
    asked.push(url);
    return Promise.resolve(new Response(JSON.stringify(found), { status }));
  };
}

const show = (fetch: LeagueFetch): void => {
  render(<NearGoalApp serverUrl="https://example.test" storage={new Store()} fetch={fetch} />);
};

const names = (): string[] =>
  screen
    .getAllByRole("rowheader")
    .map((cell) => cell.querySelector(".otng-name")?.firstChild?.textContent ?? "");

beforeEach(() => {
  asked.length = 0;
  forgetAccountProbe();
});
afterEach(cleanup);

describe("chances near the goal line", () => {
  it("colors the position and leaves no comma before the club", async () => {
    show(server(FOUND));
    await screen.findAllByRole("rowheader");
    const meta = screen.getAllByRole("rowheader")[0]?.querySelector(".op-meta");
    expect(meta?.querySelector("[data-pos]")?.textContent).toMatch(/^(QB|RB|WR)$/);
    expect(meta?.textContent).not.toContain(",");
  });

  it("ranks by carries and targets in the zone chosen", () => {
    expect(ranked(FOUND.rows, "inside20", "All").map((r) => r.name)).toEqual([
      "Wes Out",
      "Ann Back",
      "Quin Passer",
    ]);
    expect(ranked(FOUND.rows, "inside5", "All").map((r) => r.name)).toEqual([
      "Quin Passer",
      "Ann Back",
    ]);
  });

  it("shows the table, the zones, and says what a quarterback's carries are", async () => {
    show(server(FOUND));
    await screen.findByRole("table");
    expect(names()).toEqual(["Wes Out", "Ann Back", "Quin Passer"]);
    expect(screen.getByText("80%")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Inside the 5" }));
    expect(names()).toEqual(["Quin Passer", "Ann Back"]);
    fireEvent.click(screen.getByRole("button", { name: "QB" }));
    expect(screen.getByText(words.QUARTERBACKS, { exact: false })).toBeTruthy();
    expect(names()).toEqual(["Quin Passer"]);
  });

  it("asks again for other weeks", async () => {
    show(server(FOUND));
    await screen.findByRole("table");
    fireEvent.click(screen.getByRole("button", { name: "Last week" }));
    await waitFor(() => expect(asked.some((url) => url.endsWith("weeks=1"))).toBe(true));
  });

  it("cuts a long list and shows the rest on request", async () => {
    const many = Array.from({ length: SHOWN + 2 }, (_, n) => row(`Player ${n}`));
    show(server({ ...FOUND, rows: many }));
    await screen.findByRole("table");
    expect(names()).toHaveLength(SHOWN);
    fireEvent.click(screen.getByRole("button", { name: `Show all ${SHOWN + 2}` }));
    expect(names()).toHaveLength(SHOWN + 2);
  });

  it("says when nothing is counted, and when the server fails", async () => {
    show(server({ season: null, through: null, rows: [] }));
    await screen.findByText(words.NOT_YET);
    cleanup();
    show(server({}, 500));
    await screen.findByRole("button", { name: /try again/i });
  });
});
