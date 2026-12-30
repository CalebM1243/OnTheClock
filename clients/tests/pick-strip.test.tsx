/** The strip of picks under the live clock: who went, who is picking, who comes next. */
import { act, cleanup, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftSnapshot } from "../src/core/api.gen";
import { liveBoard } from "../src/dashboard/live-board";
import { nextUp } from "../src/dashboard/pick-order";
import { PickStrip } from "../src/dashboard/PickStrip";
import { PICK_STRIP_CSS } from "../src/dashboard/pick-strip.styles";
import { LivePanel } from "../src/ui/LivePanel";
import type { DraftStore } from "../src/core/state";
import { NOW, auctionState, demoState } from "./helpers";

afterEach(cleanup);

const board = (picksMade: number): DraftSnapshot => demoState({ picksMade }).live!.snapshot;
const cells = (of: string) =>
  [...document.querySelectorAll(`${of} .otd-strip-cell`)].map((cell) => cell.textContent);

describe("who picks next", () => {
  it("runs from the pick after the clock's to the person's own, and stops there", () => {
    // Twelve teams, seat 7: after 26 picks the 27th is on the clock and theirs is the 31st.
    const next = nextUp(board(26), 7, 12);
    expect(next.map((one) => one.pickNo)).toEqual([28, 29, 30, 31]);
    expect(next.map((one) => one.mine)).toEqual([false, false, false, true]);
    expect(next.every((one) => one.team !== "")).toBe(true);
  });

  it("names a team twice where the snake turns", () => {
    // Picks 36 and 37 are the same seat's.
    const next = nextUp(board(34), 7, 3);
    expect(next.map((one) => one.pickNo)).toEqual([36, 37, 38]);
    expect(next[0]?.team).toBe(next[1]?.team);
    expect(next[2]?.team).not.toBe(next[1]?.team);
  });

  it("gives a traded pick to the team that holds it, also where no turn says so", () => {
    const base = board(34);
    const { slotToManagerId } = base.context;
    const traded = {
      ...base,
      turns: base.turns.filter((turn) => turn.nextPickNo !== 37),
      context: {
        ...base.context,
        tradedPicks: [
          {
            round: 4,
            originalManagerId: slotToManagerId["12"]!,
            ownerManagerId: slotToManagerId["7"]!,
          },
        ],
      },
    };
    expect(nextUp(traded, 7, 5).find((one) => one.pickNo === 37)?.mine).toBe(true);
  });

  it("passes over a keeper's place, and ends with the draft", () => {
    const base = board(26);
    const kept = { ...base.picks[0]!, pickNo: 28, isKeeper: true };
    const next = nextUp({ ...base, picks: [...base.picks, kept] }, 7, 12);
    expect(next.map((one) => one.pickNo)).toEqual([29, 30, 31]);
    const { teams, rounds } = base.context.settings;
    const last = { ...base.onTheClock!, pickNo: teams * rounds };
    expect(nextUp({ ...base, onTheClock: last }, 7, 12)).toEqual([]);
  });

  it("has nobody to name in an auction", () => {
    expect(nextUp(auctionState().live!.snapshot, 7, 5)).toEqual([]);
  });
});

describe("the strip", () => {
  it("draws the latest picks newest first, then the team picking, then up to the person", () => {
    const snapshot = board(28);
    render(<PickStrip snapshot={snapshot} slot={7} />);
    const taken = cells(".otd-strip-taken");
    expect(taken).toHaveLength(8);
    const newest = snapshot.picks.find((pick) => pick.pickNo === 28)!;
    expect(taken[0]).toContain(newest.player.name.split(" ").at(-1));
    expect(document.querySelector(".otd-strip-now")?.textContent).toMatch(/picking$/);
    expect(cells(".otd-strip-after")).toHaveLength(2);
    expect(cells(".otd-strip-after").at(-1)).toBe("You3.07");
  });

  it("marks the person's own pick among the latest", () => {
    render(<PickStrip snapshot={board(31)} slot={7} />);
    expect(document.querySelectorAll(".otd-strip-taken [data-mine]")).toHaveLength(1);
  });

  it("holds nobody up as picking while the draft is paused", () => {
    render(<PickStrip snapshot={{ ...board(28), status: "paused" }} slot={7} />);
    expect(document.querySelector(".otd-strip-now")).toBeNull();
  });
});

describe("a pick that lands", () => {
  const animate = vi.fn();
  beforeEach(() => {
    animate.mockClear();
    Element.prototype.animate = animate as never;
  });
  afterEach(() => {
    delete (Element.prototype as { animate?: unknown }).animate;
    vi.unstubAllGlobals();
  });

  it("moves the strip along once; opening, the same board and an undone pick move nothing", () => {
    const { rerender } = render(<PickStrip snapshot={board(27)} slot={7} />);
    expect(animate).not.toHaveBeenCalled();
    rerender(<PickStrip snapshot={board(28)} slot={7} />);
    expect(animate).toHaveBeenCalledTimes(8);
    animate.mockClear();
    rerender(<PickStrip snapshot={board(28)} slot={7} />);
    rerender(<PickStrip snapshot={board(27)} slot={7} />);
    expect(animate).not.toHaveBeenCalled();
  });

  it("stands still for a person who asked for less motion", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const { rerender } = render(<PickStrip snapshot={board(27)} slot={7} />);
    rerender(<PickStrip snapshot={board(28)} slot={7} />);
    expect(animate).not.toHaveBeenCalled();
  });
});

describe("the bar of the time left", () => {
  const show = (seconds: number | null) => {
    const state = structuredClone(demoState({ picksMade: 26 }));
    const { settings } = state.live!.snapshot.context;
    (settings as { pickTimerSeconds: number | null }).pickTimerSeconds = seconds;
    const store = { state, subscribe: () => () => undefined } as unknown as DraftStore;
    const none = (): void => undefined;
    void act(() => {
      render(
        <LivePanel
          store={store}
          slot={7}
          onChooseSlot={none}
          onRetry={none}
          now={() => NOW}
          board={liveBoard}
        />,
      );
    });
    return document.querySelector<HTMLElement>(".otc-clock")!.style.getPropertyValue("--left");
  };

  it("says the share that is left, and is not there without a clock or in a slow draft", () => {
    const left = Number(show(90));
    expect(left).toBeGreaterThan(0);
    expect(left).toBeLessThanOrEqual(1);
    cleanup();
    expect(show(null)).toBe("");
    cleanup();
    expect(show(8 * 3600)).toBe("");
  });

  it("is drawn from the share itself: a clock that lost its time keeps an empty style", () => {
    expect(PICK_STRIP_CSS).not.toContain("[style]");
  });
});
