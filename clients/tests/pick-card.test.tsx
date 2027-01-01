/** The pick card's band and its sentences (issues #2460 and #2461). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Option } from "../src/core/api.gen";
import type { ChannelMessage } from "../src/core/messages";
import { reduce, type DraftState } from "../src/core/state";
import { buildView, reasonsFor } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { Panel, SEEN_MS } from "../src/ui/Panel";
import { NOW, demo, demoState } from "./helpers";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

type AdviceMessage = Extract<ChannelMessage, { type: "advice" }>;

/** The demo's board on the person's turn, with the first options' gaps as given. */
function board(gaps: (number | null)[], planned = true): DraftState {
  const message = structuredClone(
    demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "advice"),
  ) as any;
  const advice = message.advice.advice;
  advice.orderedBy = planned ? "planner" : "advice";
  message.advice.onTheClock = true;
  gaps.forEach((gap, i) => (advice.options[i].behindBest = gap));
  advice.options.length = gaps.length;
  return reduce(demoState({ picksMade: 30 }), {
    kind: "message",
    message: message as AdviceMessage,
  });
}

const best = (state: DraftState) => buildView(state, 7, NOW).advice.best!;

describe("the band", () => {
  it.each([
    [0.5, "toss", "Toss-up"],
    [3.4, "lead", "3"],
    [0.8, "toss", "Toss-up"],
    [0.9, "toss", "Toss-up"],
    [20, "lead", "20"],
    [3.0, "toss", "Toss-up"],
  ])("a next player %s behind is a %s", (gap, kind, big) => {
    expect(best(board([0, gap, 40])).band).toMatchObject({ kind, big });
  });

  it("is the role alone with one option, or before the whole-draft answer", () => {
    expect(best(board([0])).band).toBeNull();
    expect(best(board([0, 20], false)).band).toBeNull();
  });

  it("says the lead by name, and what the pick adds under Why", () => {
    const pick = best(board([0, 20]));
    expect(pick.band).toMatchObject({ small: "points over the season" });
    expect(pick.band!.words).toMatch(/^better than /);
    expect(pick.reasons.at(-1)).toMatch(/^Adds \d+ points to your team .* at tight end later\.$/);
    render(
      <Panel view={buildView(board([0, 20]), 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />,
    );
    expect(document.querySelector(".otc-best-value")?.textContent).toMatch(/^20better than /);
    expect(screen.queryByText("points added")).toBeNull();
  });
});

const option = (over: Partial<Option>): Option => ({
  playerId: "p",
  name: "A Player",
  position: "RB",
  nflTeam: null,
  findings: [],
  points: 200,
  value: 20,
  teamValue: 20,
  role: "bench",
  slot: null,
  depth: 2,
  replaces: null,
  pHere: 1,
  stays: 0.89,
  nextBest: 12.4,
  score: 30,
  behindBest: 0,
  pTop: null,
  ...over,
});

describe("the sentences in a toss-up", () => {
  const first = option({ position: "RB" });
  const other = (stays: number | null, name = "TreVeyon Henderson") =>
    option({ playerId: "q", name, stays });
  const said = (second: Option) =>
    reasonsFor(first, second, true, "12.06", null, [], true, { rest: [second], tossUp: true });

  it("doesn't call one of several the best value, and says who is likelier to be gone", () => {
    expect(said(other(0.77)).slice(0, 2)).toEqual([
      "89% likely to last to 12.06.",
      "Henderson is likelier to be gone by 12.06.",
    ]);
    expect(said(other(0.77, "Jaxon Smith-Njigba"))[1]).toBe(
      "Smith-Njigba is likelier to be gone by 12.06.",
    );
  });

  it("says nothing of it under ten points, or where a chance isn't known", () => {
    for (const second of [other(0.8), other(null), other(0.95)]) {
      expect(said(second).join(" ")).not.toContain("likelier");
    }
    expect(said(other(0.79))[1]).toContain("likelier");
  });
});

describe("Was X a moment ago", () => {
  const show = (state: DraftState) => (
    <Panel view={buildView(state, 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />
  );
  /** The same board, the first two options the other way round and `gap` apart. */
  function swapped(gap: number): DraftState {
    const state = board([0, gap]);
    const copy = structuredClone(state) as any;
    const options = copy.advice.advice.advice.options;
    [options[0], options[1]] = [options[1], options[0]];
    options[0].behindBest = 0;
    options[1].behindBest = gap;
    return copy as DraftState;
  }

  it.each([
    [2, false],
    [8, true],
  ])("a change to a player %s ahead is said: %s", async (gap, is) => {
    vi.useFakeTimers();
    const view = render(show(board([0, gap])));
    await vi.advanceTimersByTimeAsync(SEEN_MS + 100);
    view.rerender(show(swapped(gap)));
    await vi.advanceTimersByTimeAsync(100);
    expect(document.querySelector(".otc-was") !== null).toBe(is);
  });
});
