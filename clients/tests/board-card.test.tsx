/** The finished draft board as one picture (issue #2072). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DraftPick } from "../src/core/api.gen";
import { backwards, boardCard, boardSize, boxes } from "../src/share/board-card";
import { boardOf, readBoard, type BoardData } from "../src/share/board-data";
import { BoardButton } from "../src/share/BoardButton";
import { fitScale, MOST_PIXELS } from "../src/share/canvas";
import { fakeContext } from "./share-canvas";

afterEach(cleanup);

/** A pick by the team in `column`, at `round`.`inRound`, of the draft spot `slot`. */
function pick(
  round: number,
  inRound: number,
  slot: number,
  extra: {
    name?: string;
    column?: number;
    price?: number;
    kept?: boolean;
    position?: string;
  } = {},
): DraftPick {
  const { name = `Player ${round}${slot}`, column = slot, price, kept = false } = extra;
  return {
    draftSlot: slot,
    round,
    roundPick: inRound,
    auctionAmount: price ?? null,
    isKeeper: kept,
    manager: {
      draftSlot: column,
      displayName: "Secret Manager",
      teamName: "Secret Team",
      platformId: "secret",
    },
    player: { name, position: extra.position ?? "RB", nflTeam: "ATL" },
  } as unknown as DraftPick;
}

/** A whole draft: a snake, or with `from` as the reversal round. */
function draft(teams: number, rounds: number, reversal = 0): DraftPick[] {
  const picks: DraftPick[] = [];
  for (let r = 1; r <= rounds; r++) {
    let back = r % 2 === 0;
    if (reversal > 0 && r >= reversal) back = !back;
    for (let n = 1; n <= teams; n++) picks.push(pick(r, n, back ? teams + 1 - n : n));
  }
  return picks;
}

const shape = { teams: 4, rounds: 4, auction: false, slot: 2 };

function words(data: BoardData, marked = true): string[] {
  const { context, drawn } = fakeContext();
  boardCard(data, marked).draw(context);
  return drawn.map((d) => d.text);
}

describe("the board a picture is drawn from", () => {
  it("draws a snake with its picks, clubs and positions, and no one's name", () => {
    const data = boardOf(draft(4, 4), shape);
    const said = words(data).join("\n");
    expect(said).toContain("P. 11");
    expect(said).toContain("RB · ATL");
    expect(said).toContain("2.01");
    expect(said).not.toMatch(/Secret|secret/);
    expect([1, 2, 3, 4].map((r) => backwards(data, r))).toEqual([false, true, false, true]);
    expect(boardCard(data, true).alt).not.toMatch(/Secret|spot|column|2 is/);
  });

  it("follows a third round reversal", () => {
    const data = boardOf(draft(4, 4, 3), shape);
    expect([1, 2, 3, 4].map((r) => backwards(data, r))).toEqual([false, true, true, false]);
  });

  it("puts a traded pick under the team that made it, with where it came from", () => {
    const picks = [pick(1, 1, 1), pick(1, 2, 2, { column: 1 })];
    const data = boardOf(picks, shape);
    expect(boxes(data).get("1:1")).toHaveLength(2);
    expect(words(data)).toContain("RB · ATL · from 2");
  });

  it("says who was kept", () => {
    expect(words(boardOf([pick(1, 1, 1, { kept: true })], shape))).toContain("Kept");
  });

  it("lists an auction by team, the dearest first", () => {
    const picks = [
      pick(1, 1, 1, { price: 5, name: "Cheap Man" }),
      pick(1, 2, 1, { price: 60, name: "Dear Man" }),
    ];
    const data = boardOf(picks, { ...shape, auction: true });
    expect(boxes(data).get("1:1")?.[0]?.name).toBe("Dear Man");
    expect(boxes(data).get("2:1")?.[0]?.at).toBe("$5");
    expect(words(data)).not.toContain("→");
  });

  it("is 2400 wide or more for twelve teams, and fits a phone's canvas at its largest", () => {
    const [width] = boardSize(boardOf(draft(12, 15), { ...shape, teams: 12, rounds: 15 }));
    expect(width).toBeGreaterThanOrEqual(2400);
    const [wide, tall] = boardSize(boardOf([], { ...shape, teams: 32, rounds: 30 }));
    const scale = fitScale(wide, tall);
    expect(wide * scale * tall * scale).toBeLessThanOrEqual(MOST_PIXELS + 1);
    expect(scale).toBeGreaterThan(0.75);
    expect(fitScale(1080, 1350)).toBe(1);
  });

  it("cuts a long name to its box", () => {
    const data = boardOf([pick(1, 1, 1, { name: `A ${"Verylong".repeat(8)}` })], shape);
    const { context, drawn } = fakeContext();
    boardCard(data, true).draw(context);
    const name = drawn.find((d) => d.text.endsWith("…"));
    expect((name?.right ?? 0) - (name?.left ?? 0)).toBeLessThan(200);
  });

  it("leaves no trace of your spot with the mark off", () => {
    const data = boardOf(draft(4, 4), shape);
    const calls = (marked: boolean, mine: number | null): number => {
      const { context } = fakeContext();
      const stroke = vi.fn();
      (context as unknown as { stroke: () => void }).stroke = stroke;
      boardCard({ ...data, mine }, marked).draw(context);
      return stroke.mock.calls.length;
    };
    // The same strokes as a board that knows no spot at all; one more with the mark.
    expect(calls(false, 2)).toBe(calls(false, null));
    expect(calls(true, 2)).toBe(calls(false, 2) + 1);
    expect(words(data, false)).toEqual(words({ ...data, mine: 3 }, false));
  });

  it("reads a kept board back, and refuses what isn't one", () => {
    const data = boardOf(draft(4, 2), shape);
    expect(readBoard(JSON.parse(JSON.stringify(data)))).toEqual(data);
    expect(readBoard(null)).toBeNull();
    expect(readBoard({ teams: 400, rounds: 1, picks: [] })).toBeNull();
    expect(readBoard({ teams: 4, rounds: 2, picks: [{ column: 9 }] })?.picks).toEqual([]);
  });
});

describe("the button", () => {
  it("is not there for a board with no picks", () => {
    const empty = render(<BoardButton board={boardOf([], shape)} />);
    expect(empty.container.childElementCount).toBe(0);
  });

  it("opens the sheet with the mark on, and lets it be turned off", async () => {
    render(<BoardButton board={boardOf(draft(4, 4), shape)} />);
    fireEvent.click(screen.getByRole("button", { name: "Share the board" }));
    const mark = await screen.findByRole<HTMLInputElement>("checkbox", {
      name: "Mark my team",
      hidden: true,
    });
    expect(mark.checked).toBe(true);
    fireEvent.click(mark);
    expect(mark.checked).toBe(false);
  });
});
