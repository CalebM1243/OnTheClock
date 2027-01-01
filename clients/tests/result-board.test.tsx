/** The finished draft as a colored board (issue #2310): a made-up league. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SeasonDraftPick, SeasonDraftReport } from "../src/core/api.gen";
import { wishBoard } from "../src/league/board-wish";
import { parseDeepLink } from "../src/league/deep-link";
import { PLAY_MS, ResultBoard } from "../src/league/ResultBoard";
import { resultBoard, standouts, step } from "../src/league/result-board";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function pick(pickNo: number, round: number, team: number, over = 0, more = {}): SeasonDraftPick {
  return {
    pickNo,
    slot: pickNo,
    round,
    team,
    name: `Player Number${pickNo}`,
    position: "RB",
    amount: null,
    keeper: false,
    value: 100 + over,
    expected: 100,
    over,
    playerId: `p${pickNo}`,
    ...more,
  };
}

/** A snake of three teams: the order of round 2 and on is given. */
function draft(rounds: readonly (readonly number[])[]): SeasonDraftPick[] {
  return rounds.flatMap((teams, r) =>
    teams.map((team, i) => pick(r * teams.length + i + 1, r + 1, team, (i - 1) * 40)),
  );
}

function report(picks: readonly SeasonDraftPick[], more: Partial<SeasonDraftReport> = {}) {
  return {
    kind: "snake",
    teams: 3,
    picks,
    teamDrafts: [{ team: 1, grade: "A" }],
    teamNames: { "1": "Ants", "2": "Bees", "3": "Cats" },
    ...more,
  } as unknown as SeasonDraftReport;
}

const teamsByColumn = (made: SeasonDraftReport): (number | undefined)[][] =>
  resultBoard(made).rows.map((row) => row.map((cell) => cell?.team));

const onBoard = (made: SeasonDraftReport): number[] =>
  resultBoard(made)
    .rows.flat()
    .flatMap((cell) => (cell === undefined ? [] : [cell.pickNo]))
    .sort((a, b) => a - b);

describe("where each pick goes", () => {
  const straight = [1, 2, 3];

  it.each([
    [
      "a snake",
      [
        [1, 2, 3],
        [3, 2, 1],
        [1, 2, 3],
      ],
    ],
    [
      "a third-round reversal",
      [
        [1, 2, 3],
        [3, 2, 1],
        [3, 2, 1],
      ],
    ],
    [
      "a straight order",
      [
        [1, 2, 3],
        [1, 2, 3],
        [1, 2, 3],
      ],
    ],
  ])("keeps each team in its column in %s", (_, rounds) => {
    const made = report(draft(rounds));
    expect(teamsByColumn(made)).toEqual([straight, straight, straight]);
    expect(resultBoard(made).columns.map((c) => c.team)).toEqual(straight);
    expect(onBoard(made)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9]);
  });

  it("leaves a traded pick in its column, with the team that made it", () => {
    const rounds = [
      [1, 2, 3],
      [3, 1, 1],
      [1, 2, 3],
    ];
    expect(teamsByColumn(report(draft(rounds)))[1]).toEqual([1, 1, 3]);
  });

  it("puts an auction in the order each team bought", () => {
    const picks = [pick(1, 1, 2), pick(2, 1, 1), pick(3, 1, 2)];
    const made = report(picks, { kind: "auction" });
    expect(resultBoard(made).columns.map((c) => c.team)).toEqual([1, 2]);
    expect(teamsByColumn(made)).toEqual([
      [1, 2],
      [undefined, 2],
    ]);
  });

  it("never drops a pick, even with two numbered into one cell", () => {
    const picks = [pick(1, 1, 1), pick(1, 1, 2), pick(3, 1, 3)];
    expect(onBoard(report(picks))).toEqual([1, 1, 3]);
  });
});

describe("the colors", () => {
  it.each([
    [-100, 0],
    [-30, 1],
    [0, 2],
    [30, 3],
    [100, 4],
  ])("puts %d points at step %d", (over, found) => {
    expect(step(pick(1, 1, 1, over), 100)).toBe(found);
  });

  it("leaves kept and unrated picks grey and out of the best and worst", () => {
    const kept = pick(1, 1, 1, 90, { keeper: true });
    const defender = pick(2, 1, 2, -90, { unrated: true });
    expect([step(kept, 100), step(defender, 100)]).toEqual([null, null]);
    expect([...standouts([kept, defender, pick(3, 1, 3, 5), pick(4, 2, 3, -5)])]).toEqual([3, 4]);
  });
});

describe("the card", () => {
  const picks = draft([
    [1, 2, 3],
    [3, 2, 1],
  ]);
  const show = (): void => {
    render(<ResultBoard report={report(picks)} names={report(picks).teamNames} />);
    fireEvent.click(screen.getByRole("button", { name: "Show the board" }));
  };
  const names = (): number => document.querySelectorAll(".otrb-name").length;

  it("shows the whole board with its numbers, and one team when asked", () => {
    show();
    expect(names()).toBe(6);
    expect(document.body.textContent).toContain("+40");
    fireEvent.click(screen.getByRole("button", { name: /Ants/ }));
    expect(document.querySelectorAll("td[data-dim]")).toHaveLength(4);
  });

  it("plays the picks in order and can be moved by hand", () => {
    vi.useFakeTimers();
    show();
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    expect(names()).toBe(0);
    void act(() => void vi.advanceTimersByTime(PLAY_MS / 6 + 1));
    expect(names()).toBe(1);
    fireEvent.input(screen.getByRole("slider"), { target: { value: "4" } });
    expect(names()).toBe(4);
    expect(screen.getByRole("button", { name: "Carry on" })).toBeTruthy();
  });

  it("opens at once when its address asked for it, the one time", () => {
    expect(parseDeepLink("#draft/board")).toMatchObject({ tab: "draft", board: true });
    expect(parseDeepLink("#draft")?.board).toBeUndefined();
    wishBoard();
    render(<ResultBoard report={report(picks)} names={{}} />);
    expect(names()).toBe(6);
    cleanup();
    render(<ResultBoard report={report(picks)} names={{}} />);
    expect(names()).toBe(0);
  });

  it("has no Play where motion is turned down", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    show();
    expect(screen.queryByRole("button", { name: "Play" })).toBeNull();
    expect(names()).toBe(6);
  });
});
