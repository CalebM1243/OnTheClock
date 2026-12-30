/** The bench and injured reserve under the best lineup (#2948). */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut } from "../src/core/api.gen";
import { BestLineupTable } from "../src/league/BestLineup";

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
});

function player(id: string, name: string, over: Partial<LineupPlayerOut> = {}): LineupPlayerOut {
  return {
    playerId: id,
    name,
    position: "WR",
    team: "ARI",
    injury: null,
    projected: 8,
    low: 2,
    high: 16,
    counted: null,
    kickoff: "2026-12-27T21:05:00Z",
    ...over,
  };
}

const STARTER = player("s", "Starter One", { projected: 14, high: 25 });
const SPARE = player("b", "Bench One");
const HURT = player("i", "Hurt One", { injury: "IR", projected: 0, low: 0, high: 0 });

function draw(over: object = {}): HTMLElement {
  vi.stubEnv("TZ", "America/Chicago");
  const lineup = {
    holes: [],
    changes: [],
    opponent: "Rams",
    best: [{ slot: "WR", player: STARTER }],
    ...over,
  } as unknown as LineupOut;
  return render(<BestLineupTable lineup={lineup} />).container as HTMLElement;
}

const headings = (c: HTMLElement): string[] =>
  [...c.querySelectorAll(".otl-group th")].map((h) => h.textContent ?? "");
const names = (c: HTMLElement): string[] =>
  [...c.querySelectorAll("tbody strong")].map((s) => s.textContent ?? "");
const points = (c: HTMLElement, name: string): string =>
  [...c.querySelectorAll("tbody tr")]
    .find((tr) => tr.querySelector("strong")?.textContent === name)
    ?.querySelector(".otl-seat-pts")
    ?.textContent?.replace(/\s+/g, " ")
    .trim() ?? "";

describe("the bench and injured reserve", () => {
  it("an answer without them draws as before", () => {
    const c = draw();
    expect(c.querySelectorAll("tbody")).toHaveLength(1);
    expect(headings(c)).toEqual([]);
    expect(names(c)).toEqual(["Starter One"]);
  });

  it("stand under the starters, each under its heading", () => {
    const c = draw({ bench: [SPARE], reserve: [HURT] });
    expect(headings(c)).toEqual(["Bench", "Injured reserve"]);
    expect(names(c)).toEqual(["Starter One", "Bench One", "Hurt One"]);
    expect(points(c, "Bench One")).toBe("8.02–16");
  });

  it("names the taxi squad when one of them is on it", () => {
    expect(headings(draw({ reserve: [{ ...HURT, taxi: true }] }))).toEqual([
      "Injured reserve and taxi",
    ]);
  });

  it("says sit on a bench player the changes sit", () => {
    const changes = [{ start: null, sit: SPARE, moves: [] }];
    expect(points(draw({ bench: [SPARE], changes }), "Bench One")).toBe("8.0 sit");
  });

  it("says Bye with no bar for one whose club has no game", () => {
    const { kickoff: _, ...off } = player("b", "Bye One", { projected: 0, low: 0, high: 0 });
    const c = draw({ bench: [off] });
    const row = [...c.querySelectorAll("tbody tr")].at(-1);
    expect(row?.textContent).toContain("Bye");
    expect(row?.querySelector(".otl-range-bar")).toBeNull();
    expect(points(c, "Bye One")).toBe("0.0");
  });

  it("puts every player on one scale", () => {
    const c = draw({ bench: [player("b", "Big One", { high: 50 })] });
    const bars = [...c.querySelectorAll<HTMLElement>(".otl-range .otl-range-bar")];
    expect(bars.map((b) => b.style.getPropertyValue("--b"))).toEqual(["50.0%", "100.0%"]);
  });

  it("calls a best ball bench what isn't counted, once games are on", () => {
    const live = { points: 1, opponentPoints: 1, left: 1, opponentLeft: 1, ended: false };
    expect(headings(draw({ bench: [SPARE], bestBall: true }))).toEqual(["Bench"]);
    cleanup();
    expect(headings(draw({ bench: [SPARE], bestBall: true, live }))).toEqual([
      "Not counted so far",
    ]);
  });
});
