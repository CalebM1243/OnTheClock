/** The edges of "your pick" (issue #2429): when the tab's title must stay quiet, and the
 * one signal of a turn found in its last seconds. */
import { describe, expect, it } from "vitest";

import { LOW_SECONDS, TurnSignaler, turnTitle } from "../src/core/turn-signal";
import type { ClockView, PanelView } from "../src/core/view";

function view(clock: Partial<ClockView>): PanelView {
  return {
    connection: { tone: "live" },
    boardBehind: false,
    clock: { mode: "mine", headline: "", sub: "", secondsLeft: 45, turn: "pick-7", ...clock },
  } as unknown as PanelView;
}

const title = (clock: Partial<ClockView>): string => turnTitle(view(clock), "Practice");

describe("the tab title between turns", () => {
  it("counts no picks away unless the clock is waiting", () => {
    for (const mode of ["preDraft", "paused", "complete", "noOrder"] as const) {
      expect(title({ mode, picksBefore: 2 })).toBe("Practice");
    }
    expect(title({ mode: "waiting", picksBefore: 2 })).toBe("2 picks away - Handcuff");
  });

  it("stays the page's own at none and at four picks away", () => {
    expect(title({ mode: "waiting", picksBefore: 0 })).toBe("Practice");
    expect(title({ mode: "waiting", picksBefore: 4 })).toBe("Practice");
  });
});

describe("a turn found in its last seconds", () => {
  it.each([LOW_SECONDS, LOW_SECONDS - 1])("is signaled once, with %i seconds left", (left) => {
    const s = new TurnSignaler();
    s.observe(view({ mode: "waiting", picksBefore: 1 }));
    expect(s.observe(view({ secondsLeft: left }))).toBe("start");
    expect(s.observe(view({ secondsLeft: left }))).toBeNull();
    expect(s.observe(view({ secondsLeft: 3 }))).toBeNull();
  });

  it("still gives the second signal when found a second earlier", () => {
    const s = new TurnSignaler();
    s.observe(view({ mode: "waiting", picksBefore: 1 }));
    expect(s.observe(view({ secondsLeft: LOW_SECONDS + 1 }))).toBe("start");
    expect(s.observe(view({ secondsLeft: LOW_SECONDS }))).toBe("low");
  });
});
