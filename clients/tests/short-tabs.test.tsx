/**
 * This week and Lineup on a phone say things once and in fewer lines; on a computer they
 * keep their longer form. Every move, its worth and its deadline stay in both.
 */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSwapOut } from "../src/core/api.gen";
import { BriefRow } from "../src/league/BriefRow";
import { LineupView } from "../src/league/Lineup";
import { holeMove, type Move } from "../src/league/move-row";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const NOW = Date.parse("2026-12-27T15:00:00Z");

function window900(wide: boolean): void {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: wide && query === "(min-width: 900px)",
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

const lp = (name: string, injury: string | null = null): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "RB",
  team: "KC",
  injury,
  projected: 10,
  low: 3,
  high: 18,
  locked: false,
  rain: false,
  counted: null,
  kickoff: "2026-12-27T18:00:00Z",
});

const swap = (start: string, sit: string | null, pointsChange: number): LineupSwapOut => ({
  start: lp(start),
  sit: sit === null ? null : lp(sit),
  pointsChange,
  oddsChange: 0.02,
  moves: [],
});

const LINEUP: LineupOut = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.65,
  oddsBest: 0.68,
  oddsIfTheyFix: null,
  pointsSet: 96.4,
  pointsBest: 110.2,
  weeklySource: "sleeper",
  opponentPoints: 118.6,
  holes: [
    {
      slot: "RB",
      player: lp("Hurt Back", "Out"),
      reason: "Out",
      fix: swap("Fresh Back", null, 10.2),
    },
  ],
  changes: [swap("Good One", "Poor One", 3.4)],
  upside: { kind: "more upside", swap: swap("Wild Card", "Safe Hand", -0.6) },
  closeCalls: [swap("Near Miss", "Just Ahead", -0.4)],
  best: [{ slot: "RB", player: lp("Good One") }],
  autoSubs: [
    { starter: lp("Maybe Man", "Questionable"), sub: lp("Backup Guy"), before: null },
  ] as unknown as NonNullable<LineupOut["autoSubs"]>,
  projectionsAt: "2026-12-27T12:00:00Z",
  rainPending: false,
};

function lineup(wide: boolean, out: LineupOut = LINEUP): Element {
  window900(wide);
  return render(
    <LineupView
      lineup={out}
      platform="sleeper"
      leagueId="1180208371531350016"
      now={NOW}
      compare={
        <details>
          <summary>Compare two of your players</summary>
        </details>
      }
      onRefresh={() => {}}
    />,
  ).container;
}

const cards = (page: Element): (string | null)[] =>
  [...page.querySelectorAll(".ots-card h2")].map((heading) => heading.textContent);

describe("Lineup on a phone", () => {
  it("puts holes, changes and auto-subs in one card with one way to the league's site", () => {
    const page = lineup(false);
    const card = [...page.querySelectorAll(".ots-card")].find((one) =>
      one.querySelector("h2")?.textContent?.startsWith("Do now"),
    );
    const text = card?.textContent ?? "";
    const names = ["Fresh Back", "Hurt Back", "Good One", "Poor One", "Backup Guy"];
    const at = names.map((name) => text.indexOf(name));
    expect(at.every((place) => place >= 0)).toBe(true);
    expect(at).toEqual([...at].sort((a, b) => a - b));
    expect(text).toContain("+10.2");
    expect(text).toContain("+3.4");
    expect(page.querySelectorAll('a[href*="sleeper.com"]').length).toBe(1);
  });

  it("keeps the close call, the riskier swap and Compare, each behind its own line", () => {
    const page = lineup(false);
    const folds = [...page.querySelectorAll<HTMLDetailsElement>(".otl-options > details")];
    const lines = folds.map((fold) => fold.querySelector("summary")?.textContent ?? "");
    expect(lines.length).toBe(3);
    expect(lines[0]).toContain("N. Miss over J. Ahead");
    expect(lines[0]).toContain("0.4 pts");
    expect(lines[1]).toContain("W. Card over S. Hand");
    expect(folds.some((fold) => fold.open)).toBe(false);
  });

  it("has no Other options card when there is nothing to choose", () => {
    const page = lineup(false, { ...LINEUP, upside: null, closeCalls: [] });
    expect(cards(page)).not.toContain("Other options");
  });
});

describe("Lineup on a computer", () => {
  it("keeps its longer form", () => {
    const page = lineup(true);
    expect(cards(page)).not.toContain("Other options");
    expect(page.querySelector(".otl-match[data-small]")).toBeNull();
    expect(cards(page).length).toBeGreaterThan(cards(lineup(false)).length);
  });
});

describe("a move in short", () => {
  const move = {
    key: "k",
    first: { text: "Start Good One", player: lp("Good One", "Questionable") },
    second: { text: "Sit Poor One", player: lp("Poor One", "Out") },
    tags: [{ short: "Bid $7" }],
    points: "+3.4 pts",
    span: "this week",
    notes: ["Move Shifted to FLEX"],
    before: "2026-12-27T18:00:00Z",
  } as unknown as Move;

  it("says who, the tag, the bid, by when, what it's worth and who makes way", () => {
    const { container } = render(<BriefRow move={move} />);
    const text = container.textContent ?? "";
    for (const part of [
      "Start Good One",
      "Questionable",
      "Bid $7",
      "Before Sun",
      "+3.4 pts",
      "this week",
      "Sit Poor One",
      "Out",
      "Move Shifted to FLEX",
    ])
      expect(text).toContain(part);
  });

  it("leaves out what a move doesn't have", () => {
    const bare = {
      ...move,
      first: { text: "Fill TE: the spot is empty", player: null },
      second: null,
      tags: [],
      points: null,
      span: null,
      notes: [],
      before: null,
    } as unknown as Move;
    const { container } = render(<BriefRow move={bare} />);
    expect(container.textContent?.trim()).toBe("Fill TE: the spot is empty");
  });

  const noGame = { slot: "RB", player: lp("Al Quiet"), reason: "no game or no points projected" };
  const row = (hole: LineupOut["holes"][number]): string =>
    (render(<BriefRow move={holeMove(hole, "win")} />).container.textContent ?? "").replace(
      /\s+/g,
      " ",
    );

  it("says why a spot needs fixing when no tag does and nobody can cover", () => {
    const text = row({ ...noGame, fix: null });
    expect(text).toContain("Fix RB: Al Quiet");
    expect(text).toContain("no points projected");
  });

  it("says why beside the one who makes way too", () => {
    const text = row({ ...noGame, fix: swap("Fresh Back", null, 10.2) });
    expect(text).toContain("Start Fresh Back");
    expect(text).toContain("Fix RB: Al Quiet (no points projected)");
  });

  it("doesn't say the injury twice", () => {
    const text = row({ slot: "RB", player: lp("Hurt Back", "Out"), reason: "Out", fix: null });
    expect(text.match(/Out/g)).toHaveLength(1);
  });
});
