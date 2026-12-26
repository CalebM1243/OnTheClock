/** Drafting with the advice hidden, and how often the person chose as the panel would have. */
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { useAlone, withChoice, type Top } from "../src/practice/alone";
import type { PracticeState } from "../src/practice/load";
import { Agreed } from "../src/practice/Past";
import {
  agreedWords,
  freshLast,
  lastAlone,
  loadLast,
  saveLast,
  type Choice,
} from "../src/practice/past-list";

afterEach(cleanup);

const memory = () => {
  const kept = new Map<string, string>();
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
  };
};

const DRAFT = `practice-${"ab12".repeat(8)}`;
const mine = (...picks: readonly (readonly [number, string])[]) =>
  picks.map(([pickNo, id]) => ({
    pickNo,
    round: Math.ceil(pickNo / 12),
    price: null,
    playerId: id,
    name: `Player ${id}`,
  })) as unknown as PracticeState["mine"];
const draft = (own: PracticeState["mine"], extra: Partial<PracticeState> = {}): PracticeState =>
  ({
    draftId: DRAFT,
    teams: 12,
    mine: own,
    auction: null,
    complete: false,
    byHand: false,
    ...extra,
  }) as PracticeState;
const top = (picksMade: number, playerId: string): Top => ({
  picksMade,
  playerId,
  name: `Player ${playerId}`,
});

describe("the picks compared", () => {
  it("takes the panel's choice for that very turn, never one from another turn", () => {
    const after = draft(mine([7, "a"]));
    expect(withChoice([], after, top(6, "a"))).toEqual([
      { pickNo: 7, at: "1.07", you: "Player a", top: "Player a", same: true },
    ]);
    expect(withChoice([], after, top(6, "b"))[0]).toMatchObject({ same: false, top: "Player b" });
    expect(withChoice([], after, top(5, "a"))).toEqual([]);
    expect(withChoice([], after, null)).toEqual([]);
  });

  it("drops a pick that was taken back, and counts the one made instead once", () => {
    const one = withChoice([], draft(mine([7, "a"])), top(6, "a"));
    expect(withChoice(one, draft([]), null)).toEqual([]);
    const again = withChoice([], draft(mine([7, "c"])), top(6, "a"));
    expect(withChoice(again, draft(mine([7, "c"])), top(6, "a"))).toHaveLength(1);
  });
});

describe("the advice hidden", () => {
  interface Props {
    readonly d: PracticeState;
    readonly t: Top | null;
  }
  function page(start: PracticeState, finishing = false) {
    const store = memory();
    saveLast(store, freshLast(DRAFT));
    const initialProps: Props = { d: start, t: null };
    const hook = renderHook(
      (p: { d: PracticeState; t: Top | null }) => useAlone(store, p.d, p.t, finishing),
      { initialProps },
    );
    return { store, hook, kept: () => loadLast(store, DRAFT)?.choices ?? [] };
  }

  it("counts only picks made while it is hidden, and lasts over a reload and a new draft", () => {
    const { store, hook, kept } = page(draft([]));
    hook.rerender({ d: draft([]), t: top(6, "a") });
    hook.rerender({ d: draft(mine([7, "a"])), t: null });
    expect(kept()).toEqual([]);
    void act(() => hook.result.current.set(true));
    expect(hook.result.current.on).toBe(true);
    hook.rerender({ d: draft(mine([7, "a"])), t: top(17, "b") });
    // The pick's answer and the panel's next word come apart: the choice is remembered.
    hook.rerender({ d: draft(mine([7, "a"])), t: null });
    hook.rerender({ d: draft(mine([7, "a"], [18, "c"])), t: null });
    expect(kept().map((c) => [c.at, c.you, c.top])).toEqual([["2.06", "Player c", "Player b"]]);
    expect(lastAlone(store)).toBe(true);
  });

  it("leaves out what Finish for me takes", () => {
    const { hook, kept } = page(draft([]), true);
    void act(() => hook.result.current.set(true));
    hook.rerender({ d: draft([]), t: top(6, "a") });
    hook.rerender({ d: draft(mine([7, "a"])), t: null });
    expect(kept()).toEqual([]);
  });

  it("is only for a snake draft under way", () => {
    for (const extra of [{ complete: true }, { byHand: true }, { auction: {} }]) {
      const { hook } = page(draft([], extra as Partial<PracticeState>));
      void act(() => hook.result.current.set(true));
      expect(hook.result.current).toMatchObject({ on: false, can: false });
    }
  });
});

describe("what is said at the end", () => {
  const choice = (pickNo: number, same: boolean): Choice => ({
    pickNo,
    at: `1.0${pickNo}`,
    you: `Mine ${pickNo}`,
    top: `Theirs ${pickNo}`,
    same,
  });

  it("counts, and lists only the picks that differed", () => {
    render(<Agreed choices={[choice(1, true), choice(2, false)]} />);
    fireEvent.click(screen.getByText("On your own, you and the advice agreed on 1 of 2 picks."));
    expect(
      screen.getAllByRole("row").map((tr) => [...tr.children].map((cell) => cell.textContent)),
    ).toEqual([
      ["Pick", "You took", "Advice said"],
      ["1.02", "Mine 2", "Theirs 2"],
    ]);
  });

  it("says nothing when no pick was compared", () => {
    const { container } = render(<Agreed choices={[]} />);
    expect(container.textContent).toBe("");
    expect(agreedWords([choice(1, true)])).toBe(
      "On your own, you and the advice agreed on 1 of 1 pick.",
    );
  });

  it("still reads a draft kept before there were any", () => {
    const store = memory();
    store.setItem(
      "ontheclock.practice.last.v1",
      JSON.stringify({ draftId: DRAFT, settings: null, helped: 2 }),
    );
    expect(loadLast(store, DRAFT)).toMatchObject({ helped: 2, choices: [], alone: false });
  });
});
