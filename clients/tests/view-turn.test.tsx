/** The advice card on the person's turn: toss-ups, a changed first choice, advice
 * that is for an earlier board, the "nothing better is at risk" sentence, and the
 * folded panel. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Option } from "../src/core/api.gen";
import type { ChannelMessage } from "../src/core/messages";
import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import {
  TOSS_UP_POINTS,
  adviceTitle,
  buildView,
  takenPlayers,
  reasonsFor,
  TOSS_UP_PLANNED_POINTS,
  tossUpLine,
  tossUpWith,
} from "../src/core/view";
import { demoDynasty, demoMessages } from "../src/demo/scenario";
import { Panel, Pill } from "../src/ui/Panel";
import { NOW, auctionState, demo, demoState } from "./helpers";

afterEach(cleanup);

type AdviceMessage = Extract<ChannelMessage, { type: "advice" }>;

/** The demo's on-the-clock advice with `change` applied to a copy. */
function adviceWith(change: (message: any) => void, picksMade = 30): AdviceMessage {
  const message = structuredClone(
    demoMessages(demo({ picksMade })).find((m) => m.type === "advice"),
  ) as AdviceMessage;
  change(message);
  return message;
}

function withGap(gap: number | null, planned = false, picksMade = 30): DraftState {
  const state = demoState({ picksMade });
  return reduce(state, {
    kind: "message",
    message: adviceWith((message) => {
      message.advice.advice.options[1].behindBest = gap;
      message.advice.advice.orderedBy = planned ? "planner" : "advice";
      message.advice.onTheClock = picksMade === 30;
    }),
  });
}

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
  stays: 0.97,
  nextBest: 12.4,
  score: 30,
  behindBest: 0,
  pTop: null,
  ...over,
});

describe("toss-ups", () => {
  it("is one point for a quick answer, three for the whole-draft check's", () => {
    expect(TOSS_UP_POINTS).toBe(1);
    expect(TOSS_UP_PLANNED_POINTS).toBe(3);
    expect(tossUpLine(false)).toBe(1);
    expect(tossUpLine(true)).toBe(3);
  });

  it.each([
    [0, "Toss-up with Kyren Williams"],
    [0.9, "Toss-up with Kyren Williams"],
    [1.0, "Toss-up with Kyren Williams"],
    [1.1, "Toss-up with Kyren Williams"],
    [2.9, "Toss-up with Kyren Williams"],
    [3.0, "Toss-up with Kyren Williams"],
    [3.1, null],
    [null, null],
  ])("a gap of %s on a planned order (no number said)", (gap, badge) => {
    const best = buildView(withGap(gap, true), 7, NOW).advice.best!;
    expect(best.tossUp).toBe(badge);
  });

  it.each([
    [0, "Toss-up with Kyren Williams"],
    [0.9, "Toss-up with Kyren Williams (0.9 points)"],
    [1.0, "Toss-up with Kyren Williams (1 point)"],
    [1.1, null],
    [2.9, null],
  ])("a gap of %s on a quick answer", (gap, badge) => {
    const best = buildView(withGap(gap, false), 7, NOW).advice.best!;
    expect(best.tossUp).toBe(badge);
  });

  describe("with several options inside the line", () => {
    const rows = (...gaps: number[]): Option[] =>
      gaps.map((gap, index) =>
        option({ playerId: `p${index}`, name: `Player ${index}`, behindBest: gap }),
      );

    it("names up to two, in order, and none that are outside it", () => {
      expect(tossUpWith(rows(0, 0.4, 2.5), true)).toBe("Toss-up with Player 1 and Player 2");
      expect(tossUpWith(rows(0, 0.4, 2.5, 2.9), true)).toBe("Toss-up with Player 1 and Player 2");
      expect(tossUpWith(rows(0, 0.4, 3.5), true)).toBe("Toss-up with Player 1");
      expect(tossUpWith(rows(0, 2, 5), true)).toBe("Toss-up with Player 1");
    });

    it("skips an option without a gap and keeps the quick answer to one name", () => {
      expect(tossUpWith(rows(0, 0.4, 0.5), false)).toBe("Toss-up with Player 1 (0.4 points)");
      expect(tossUpWith(rows(0, 5), true)).toBeNull();
    });
  });

  it("says no 'points ahead' with a toss-up, and a far lead in whole points, as 'about'", () => {
    const tie = buildView(withGap(2.9, true), 7, NOW).advice.best!;
    expect(tie.reasons.join(" ")).not.toContain("ahead of");
    const far = buildView(withGap(5.6, true), 7, NOW).advice.best!;
    expect(far.tossUp).toBeNull();
    expect(far.reasons.join(" ")).toContain(
      "about 6 points a season ahead of Kyren Williams with the rest of the draft played out.",
    );
    const near = buildView(withGap(3.4, true), 7, NOW).advice.best!;
    expect(near.reasons.join(" ")).toContain("about 3 points a season ahead");
  });

  it("between turns, a whole-draft lead inside the line is 'about level', with no number", () => {
    for (const gap of [2.4, 3]) {
      const best = buildView(withGap(gap, true, 20), 7, NOW).advice.best!;
      expect(best.reasons.join(" ")).toContain(
        "About level with Kyren Williams with the rest of the draft played out.",
      );
      expect(best.reasons.join(" ")).not.toMatch(/ahead of|\d points/);
    }
    const past = buildView(withGap(3.1, true, 20), 7, NOW).advice.best!;
    expect(past.reasons.join(" ")).toContain("about 3 points a season ahead of Kyren Williams");
  });

  it("leaves out 'a season' when the order is not the planner's, and 'ahead of' when it is a toss-up", () => {
    const best = buildView(withGap(0.9), 7, NOW).advice.best!;
    expect(best.tossUp).toBe("Toss-up with Kyren Williams (0.9 points)");
    expect(best.reasons.join(" ")).not.toContain("ahead of");
    const clear = buildView(withGap(5), 7, NOW).advice.best!;
    expect(clear.tossUp).toBeNull();
    expect(clear.reasons.join(" ")).toContain("5 points of team value ahead of the next option");
  });

  it("says nothing with one option, and not before the turn or on old advice", () => {
    expect(tossUpWith([option({})], false)).toBeNull();
    const alone = reduce(demoState({ picksMade: 30 }), {
      kind: "message",
      message: adviceWith((m) => (m.advice.advice.options.length = 1)),
    });
    expect(buildView(alone, 7, NOW).advice.best?.tossUp).toBeNull();
    // A plan for a later pick is not "on the clock".
    const plan = demoState({ picksMade: 29 });
    expect(buildView(plan, 7, NOW).advice.best?.tossUp).toBeNull();
    // Advice for an earlier board.
    const old = withGap(0.2);
    const stale = {
      ...old,
      advice: { ...old.advice!, advice: { ...old.advice!.advice, engineVersion: 29 } },
    };
    expect(buildView(stale, 7, NOW).advice.best?.tossUp).toBeNull();
  });

  it("draws the badge in the card", () => {
    render(
      <Panel
        view={buildView(withGap(0.9, true), 7, NOW)}
        onChooseSlot={() => {}}
        onRetry={() => {}}
      />,
    );
    expect(screen.getByText("Toss-up with Kyren Williams")).toBeTruthy();
  });
});

describe("two turns in a row: the advice was for the first one", () => {
  /** On the clock again, the advice still the on-the-clock answer for the pick before. */
  function again(): DraftState {
    const state = demoState({ picksMade: 30 });
    const live = structuredClone(state.live!) as any;
    live.snapshot.version = (live.snapshot.version as number) + 1;
    return reduce(state, { kind: "message", message: live });
  }

  it("is called 'Your pick', not 'Best pick now', and says nothing about the next pick", () => {
    const advice = buildView(again(), 7, NOW).advice;
    expect(advice.fresh).toBe(false);
    expect(advice.title).toBe("Your pick");
    expect(adviceTitle(true, "3.07", null, true)).toBe("Your pick");
    expect(adviceTitle(true, "3.07", null)).toBe("Best pick now");
    expect(advice.best?.reasons).toHaveLength(1);
  });

  it("is drawn without the amber edge while it is for the board before, amber once it is not", () => {
    const edge = () => screen.getByLabelText(/Your pick|Best pick now/).getAttribute("data-mine");
    render(<Panel onChooseSlot={() => {}} onRetry={() => {}} view={buildView(again(), 7, NOW)} />);
    expect(edge()).toBe("false");
    cleanup();
    render(
      <Panel
        onChooseSlot={() => {}}
        onRetry={() => {}}
        view={buildView(demoState({ picksMade: 30 }), 7, NOW)}
      />,
    );
    expect(edge()).toBe("true");
  });

  it("drops the odds column and its old chances while the advice is old", () => {
    const advice = buildView(again(), 7, NOW).advice;
    expect(advice.oddsLabel).toBeNull();
    expect(advice.others.every((row) => row.chance === null)).toBe(true);
    const fresh = buildView(demoState({ picksMade: 30 }), 7, NOW).advice;
    expect(fresh.oddsLabel).not.toBeNull();
  });

  it("drops the odds column when the advice for the pick before is the plan", () => {
    const [live] = demoMessages(demo({ picksMade: 30 }));
    const state = reduce(demoState({ picksMade: 29 }), { kind: "message", message: live });
    const advice = buildView(state, 7, NOW).advice;
    expect(advice.oddsLabel).toBeNull();
    expect(advice.others.every((row) => row.chance === null)).toBe(true);
  });

  it("gives no toss-up badge on a dynasty card", () => {
    const state = reduce(demoState({ picksMade: 30 }), {
      kind: "message",
      message: demoDynasty(
        adviceWith((m) => (m.advice.advice.options[1].behindBest = 0.2)),
        "startup",
      ),
    });
    expect(buildView(state, 7, NOW).advice.best?.tossUp).toBeNull();
  });
});

describe("your turn with advice for an earlier board", () => {
  /** The board with the person on the clock, the advice still the plan from a pick ago. */
  function stale(): DraftState {
    const [live] = demoMessages(demo({ picksMade: 30 }));
    return reduce(demoState({ picksMade: 29 }), { kind: "message", message: live });
  }

  it("is called 'Your pick' and gives only the reason about the lineup slot", () => {
    const view = buildView(stale(), 7, NOW);
    expect(view.clock?.mode).toBe("mine");
    expect(view.advice.fresh).toBe(false);
    expect(view.advice.title).toBe("Your pick");
    expect(view.advice.best?.reasons).toHaveLength(1);
    expect(view.advice.best?.reasons[0]).toMatch(/slot|bench|backup/);
    expect(view.advice.best?.reasons.join(" ")).not.toContain("to be there");
    expect(view.advice.best?.tossUp).toBeNull();
  });

  it("keeps the Updating line, and does not change the order of the list", () => {
    const view = buildView(stale(), 7, NOW);
    const before = demoState({ picksMade: 29 });
    const plan = buildView(before, 7, NOW);
    expect(view.advice.best?.name).toBe(plan.advice.best?.name);
    // The same order, less whoever has been taken since.
    const inOrder = (advice: typeof plan.advice) =>
      [...(advice.plan?.rows ?? []), ...advice.others]
        .sort((a, b) => a.rank - b.rank)
        .map((r) => r.name)
        .slice(advice.plan === null ? 0 : 1);
    const names = inOrder(plan.advice);
    const left = inOrder(view.advice);
    expect(names.filter((name) => left.includes(name))).toEqual(left);
    render(<Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} />);
    expect(screen.getByText(/Updating for the latest pick/)).toBeTruthy();
  });

  it("is 'Plan for ...' for old advice while someone else is picking", () => {
    const [live] = demoMessages(demo({ picksMade: 27 }));
    const state = reduce(demoState({ picksMade: 26 }), { kind: "message", message: live });
    const view = buildView(state, 7, NOW);
    expect(view.clock?.mode).not.toBe("mine");
    expect(view.advice.fresh).toBe(false);
    expect(view.advice.title).toBe("Plan for 3.07");
  });

  it("is still 'Plan for ...' when it is not yet the person's turn", () => {
    expect(buildView(demoState({ picksMade: 29 }), 7, NOW).advice.title).toBe("Plan for 3.07");
  });
});

describe("a first choice that changes while the turn is on", () => {
  /** On the clock for pick 31, with Kyren Williams put first by the later answer. */
  function swapped(from: DraftState = demoState({ picksMade: 30 })): DraftState {
    return reduce(from, {
      kind: "message",
      message: adviceWith((m) => {
        const options = m.advice.advice.options;
        [options[0], options[1]] = [options[1], options[0]];
        options[0].behindBest = 0;
        options[1].behindBest = 5;
      }),
    });
  }

  it("says who it was, until he is drafted or the pick is made", () => {
    const state = swapped();
    expect(state.firstShown).toMatchObject({ pickNo: 31, name: "Trey McBride" });
    const best = buildView(state, 7, NOW).advice.best!;
    expect(best.name).toBe("Kyren Williams");
    expect(best.changedFrom).toBe("Trey McBride");
    // He has been taken: nothing to say.
    const taken = structuredClone(state.live!) as any;
    taken.snapshot.picks.push({
      ...taken.snapshot.picks[0],
      player: { ...taken.snapshot.picks[0].player, playerKey: "sleeper:9030" },
    });
    expect(buildView({ ...state, live: taken }, 7, NOW).advice.best?.changedFrom).toBeNull();
  });

  it("says nothing once the pick is made by a third player, both still on the board", () => {
    const state = swapped();
    const live = structuredClone(state.live!) as any;
    const picks = live.snapshot.picks;
    picks.push({
      ...picks[0],
      pickNo: 31,
      player: { ...picks[0].player, playerKey: "sleeper:99999", name: "A Third Player" },
    });
    live.snapshot.picksMade = 31;
    live.snapshot.version = (live.snapshot.version as number) + 1;
    live.snapshot.onTheClock = { ...live.snapshot.onTheClock, pickNo: 32 };
    const next = reduce(state, { kind: "message", message: live });
    const taken = takenPlayers(next.live!.snapshot);
    expect(taken.has(state.firstShown!.playerId)).toBe(false);
    expect(taken.has(next.advice!.advice.advice.options[0]!.playerId)).toBe(false);
    expect(next.firstShown).toBe(state.firstShown);
    expect(buildView(next, 7, NOW).advice.best?.changedFrom).toBeNull();
  });

  it("says nothing when the first choice stays, or has only been seen once", () => {
    const state = demoState({ picksMade: 30 });
    expect(buildView(state, 7, NOW).advice.best?.changedFrom).toBeNull();
    const again = reduce(state, { kind: "message", message: adviceWith(() => undefined) });
    expect(again.firstShown).toBe(state.firstShown);
    expect(buildView(again, 7, NOW).advice.best?.changedFrom).toBeNull();
  });

  it("starts again for a new pick, a new team and a restarted feed", () => {
    const state = swapped();
    // A different pick on the clock for the same team: what is shown first is new.
    const next = reduce(state, {
      kind: "message",
      message: adviceWith((m) => {
        m.advice.pickNo = 44;
        m.advice.advice.options.reverse();
      }),
    });
    expect(next.firstShown).toMatchObject({ pickNo: 44 });
    expect(buildView(next, 7, NOW).advice.best?.changedFrom).toBeNull();
    // Another team is followed: the state starts over.
    expect(reduce(state, { kind: "otherTeam" }).firstShown).toBeNull();
    // The server's feed restarted with versions from zero.
    const [live] = demoMessages(demo({ picksMade: 12 }));
    expect(reduce(state, { kind: "message", message: live }).firstShown).toBeNull();
    expect(reduce(state, { kind: "reset" }).firstShown).toBeNull();
    // A plan for a later pick does not count as "shown on the clock".
    const plan = reduce(EMPTY_STATE, {
      kind: "message",
      message: demoMessages(demo({ picksMade: 29 }))[2],
    });
    expect(plan.firstShown).toBeNull();
  });

  it("is said in the card", () => {
    render(
      <Panel view={buildView(swapped(), 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />,
    );
    expect(screen.getByText("Was Trey McBride a moment ago.")).toBeTruthy();
  });
});

describe("reasonsFor: 'nothing better is at risk'", () => {
  const best = option({ stays: 0.97 });
  const sentence = "Nothing better is at risk before then";

  it("is said only when each of the next four is likely to last too", () => {
    const likely = [0.65, 0.9, 0.7, 0.99].map((stays) => option({ stays }));
    expect(
      reasonsFor(best, likely[0], true, "5.02", null, [], false, { rest: likely })[0],
    ).toContain(sentence);
    const risky = [option({ stays: 0.9 }), option({ stays: 0.09 }), option({ stays: 0.9 })];
    const words = reasonsFor(best, risky[0], true, "5.02", null, [], false, { rest: risky })[0];
    expect(words).toBe(
      "97% to still be there at your next pick (5.02), but still the best value now.",
    );
  });

  it("looks at four options, not the fifth, and counts the shown percent", () => {
    const four = [0.9, 0.9, 0.9, 0.9].map((stays) => option({ stays }));
    const fifth = option({ stays: 0.05 });
    expect(
      reasonsFor(best, four[0], true, null, null, [], false, { rest: [...four, fifth] })[0],
    ).toContain(sentence);
    expect(
      reasonsFor(best, four[0], true, null, null, [], false, {
        rest: [option({ stays: 0.645 })],
      })[0],
    ).toContain(sentence);
    expect(
      reasonsFor(best, four[0], true, null, null, [], false, {
        rest: [option({ stays: 0.644 })],
      })[0],
    ).not.toContain(sentence);
  });

  it("is not said when only the fourth option is unlikely to last", () => {
    const rest = [0.9, 0.9, 0.9, 0.09].map((stays) => option({ stays }));
    expect(reasonsFor(best, rest[0], true, null, null, [], false, { rest })[0]).not.toContain(
      sentence,
    );
  });

  it.each([3, 4])(
    "is not said in the view when only option %i after the best is unlikely",
    (at) => {
      const state = reduce(demoState({ picksMade: 30 }), {
        kind: "message",
        message: adviceWith((m) => {
          const options = m.advice.advice.options;
          for (const o of options) o.stays = 0.97;
          options[at].stays = 0.09;
        }),
      });
      expect(buildView(state, 7, NOW).advice.best!.reasons[0]).not.toContain(sentence);
    },
  );

  it("is said with only one option left, and not when an option has no odds", () => {
    expect(reasonsFor(best, undefined, true, null, null, [], false, { rest: [] })[0]).toContain(
      sentence,
    );
    expect(reasonsFor(best, undefined, true, null, null)[0]).toContain(sentence);
    expect(
      reasonsFor(best, undefined, true, null, null, [], false, {
        rest: [option({ stays: null })],
      })[0],
    ).not.toContain(sentence);
  });

  it("is checked in the view over the real list", () => {
    const state = reduce(demoState({ picksMade: 30 }), {
      kind: "message",
      message: adviceWith((m) => {
        const options = m.advice.advice.options;
        options[0].stays = 0.97;
        options[1].stays = 0.09;
      }),
    });
    const first = buildView(state, 7, NOW).advice.best!.reasons[0];
    expect(first).toContain("but still the best value now");
    const calm = reduce(state, {
      kind: "message",
      message: adviceWith((m) => {
        for (const o of m.advice.advice.options) o.stays = 0.97;
      }),
    });
    expect(buildView(calm, 7, NOW).advice.best!.reasons[0]).toContain(sentence);
  });
});

describe("the folded panel on your turn", () => {
  const pill = (state: DraftState) => {
    cleanup();
    render(<Pill view={buildView(state, 7, NOW)} onExpand={() => undefined} />);
    return screen.getByRole("button");
  };

  it("names the pick once the advice is fresh, with the whole name for a screen reader", () => {
    const button = pill(demoState({ picksMade: 30 }));
    expect(button.textContent).toBe("You're up: Trey McBride");
    expect(button.getAttribute("aria-label")).toBe(
      "OnTheClock: You're up: Trey McBride. Open panel",
    );
    const long = reduce(demoState({ picksMade: 30 }), {
      kind: "message",
      message: adviceWith(
        (m) => (m.advice.advice.options[0].name = "Bartholomew Longnamington-Smythe III"),
      ),
    });
    expect(pill(long).getAttribute("aria-label")).toContain("Bartholomew Longnamington-Smythe III");
  });

  it("keeps 'You're on the clock' while the advice is updating, and for plans", () => {
    const [live] = demoMessages(demo({ picksMade: 30 }));
    const updating = reduce(demoState({ picksMade: 29 }), { kind: "message", message: live });
    expect(pill(updating).textContent).toBe("You're on the clock");
    expect(pill(demoState({ picksMade: 29 })).textContent).toBe("You're up next");
  });

  it("lets connection trouble win", () => {
    const lost = reduce(demoState({ picksMade: 30 }), {
      kind: "status",
      status: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "" },
    });
    expect(pill(lost).textContent).toBe("Reconnecting");
  });

  it("leaves auctions as they were", () => {
    expect(pill(auctionState()).textContent).not.toContain("You're up");
    const view = buildView(auctionState(), 7, NOW);
    expect(view.advice.auction).not.toBeNull();
    expect(view.advice.best).toBeNull();
    expect(view.advice.title).toBe("Worth to you");
  });
});
