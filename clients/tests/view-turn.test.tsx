/** The advice card on the person's turn: toss-ups, a changed first choice, advice
 * that is for an earlier board, the "nothing better is at risk" sentence, and the
 * folded panel. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Option } from "../src/core/api.gen";
import type { ChannelMessage } from "../src/core/messages";
import { reduce, type DraftState } from "../src/core/state";
import {
  TOSS_UP_POINTS,
  adviceTitle,
  buildView,
  WORKING,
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

  it("keeps the sentence where no tiles are drawn", () => {
    const state = withGap(0.9);
    const options = state.advice!.advice.advice.options.map((option, i) => ({
      ...option,
      stays: i === 1 ? 0.1 : 0.9,
    }));
    const quick = {
      ...state,
      advice: {
        ...state.advice!,
        advice: { ...state.advice!.advice, advice: { ...state.advice!.advice.advice, options } },
      },
    };
    const best = buildView(quick, 7, NOW).advice.best!;
    expect(best.band?.kind).not.toBe("toss");
    expect(best.reasons.join(" ")).toContain("likelier to be gone");
  });

  it("says no 'points ahead' with a toss-up, and a far lead in whole points, as 'about'", () => {
    const tie = buildView(withGap(2.9, true), 7, NOW).advice.best!;
    expect(tie.reasons.join(" ")).not.toContain("ahead of");
    const far = buildView(withGap(5.6, true), 7, NOW).advice.best!;
    expect(far.tossUp).toBeNull();
    // The band says the lead; no sentence says it again.
    expect(far.band).toMatchObject({ kind: "lead", big: "6", words: "better than Kyren Williams" });
    expect(far.reasons.join(" ")).not.toContain("a season better than");
  });

  it("between turns, a whole-draft lead inside the line is 'about level', with no number", () => {
    for (const gap of [2.4, 3]) {
      const best = buildView(withGap(gap, true, 20), 7, NOW).advice.best!;
      expect(best.reasons.join(" ")).toContain(
        "About level with Kyren Williams once we play out the rest of the draft.",
      );
      expect(best.reasons.join(" ")).not.toMatch(/ahead of|\d points/);
    }
    const past = buildView(withGap(3.1, true, 20), 7, NOW).advice.best!;
    expect(past.reasons.join(" ")).toContain("About 3 points a season better than Kyren Williams");
  });

  it("leaves out 'a season' when the order is not the planner's, and 'ahead of' when it is a toss-up", () => {
    const best = buildView(withGap(0.9), 7, NOW).advice.best!;
    expect(best.tossUp).toBe("Toss-up with Kyren Williams (0.9 points)");
    expect(best.reasons.join(" ")).not.toContain("ahead of");
    const clear = buildView(withGap(5), 7, NOW).advice.best!;
    expect(clear.tossUp).toBeNull();
    expect(clear.reasons.join(" ")).toContain("5 points ahead of Kyren Williams");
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

  const draw = (state: DraftState) => {
    const view = buildView(state, 7, NOW);
    render(<Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} />);
    return view.advice;
  };
  const tiles = () => [...document.querySelectorAll(".otc-level-tile")];

  /** A whole-draft toss-up of the first `level` options, each with a chance to last. */
  function tied(level: number, stays: readonly (number | null)[]): DraftState {
    const state = withGap(0.9, true);
    const options = state.advice!.advice.advice.options.map((option, i) => ({
      ...option,
      behindBest: i === 0 ? 0 : i < level ? 0.9 : 8 + i,
      stays: i < stays.length ? stays[i]! : option.stays,
    }));
    return {
      ...state,
      advice: {
        ...state.advice!,
        advice: { ...state.advice!.advice, advice: { ...state.advice!.advice.advice, options } },
      },
    };
  }

  it("draws two level players side by side, each with his chance, in place of the band", () => {
    const advice = draw(tied(2, [0.98, 0.1]));
    expect(document.querySelector(".otc-lead-band")).toBeNull();
    expect(document.querySelector(".otc-tossup")).toBeNull();
    expect(tiles()).toHaveLength(2);
    expect(tiles()[0]!.getAttribute("data-on")).toBe("true");
    expect(tiles()[1]!.getAttribute("data-on")).toBeNull();
    const when = advice.oddsLabel!.replace(/^There /, "");
    expect(tiles()[1]!.querySelector(".otc-level-odds")!.textContent).toBe(`10% ${when}`);
    expect(tiles()[1]!.querySelector(".otc-level-odds")!.getAttribute("data-level")).toBe("low");
    const [first, second] = [advice.best!.name, "Kyren Williams"];
    expect(document.querySelector(".otc-level-head .otc-sr")!.textContent).toBe(
      `Toss-up: ${first} and ${second}.`,
    );
    expect(tiles()[1]!.querySelector(".otc-sr")!.textContent).toContain(`${advice.oddsLabel}: 10%`);
    expect(document.querySelector(".otc-level-head .otc-card-role")!.textContent).toBe(
      advice.best!.role,
    );
    // The tiles say it, so no sentence does.
    expect(advice.best!.reasons.join(" ")).not.toContain("likelier to be gone");
  });

  it.each([
    [3, 3, null],
    [4, 3, "+1"],
  ])("with %i level players draws %i tiles", (level, drawn, more) => {
    draw(tied(level, [0.9, 0.5, 0.4, 0.3]));
    expect(tiles()).toHaveLength(drawn);
    expect(document.querySelector(".otc-level-more")?.textContent ?? null).toBe(more);
  });

  it("leaves a missing chance out, never 0%", () => {
    draw(tied(2, [0.9, null]));
    expect(tiles()[1]!.querySelector(".otc-level-odds")).toBeNull();
    expect(tiles()[1]!.textContent).not.toContain("%");
  });

  it("keeps the ordinary band and the sentence without a tie", () => {
    const advice = draw(withGap(9, true));
    expect(document.querySelector(".otc-level")).toBeNull();
    expect(advice.best!.band?.kind).toBe("lead");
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

  it("is not called 'Best pick now' yet, and says nothing about the next pick", () => {
    const advice = buildView(again(), 7, NOW).advice;
    expect(advice.fresh).toBe(false);
    expect(advice.title).toBe(WORKING);
    expect(adviceTitle(true, "3.07", null, true)).toBe("Your pick");
    expect(adviceTitle(true, "3.07", null)).toBe("Best pick now");
    // The band already says where he starts.
    expect(advice.best?.reasons).toEqual([]);
  });

  it("is drawn without the amber edge while it is for the board before, amber once it is not", () => {
    const edge = () =>
      screen.getByLabelText(/Working out your pick|Best pick now/).getAttribute("data-mine");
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

  it("is still being worked out and gives only the reason about the lineup slot", () => {
    const view = buildView(stale(), 7, NOW);
    expect(view.clock?.mode).toBe("mine");
    expect(view.advice.fresh).toBe(false);
    expect(view.advice.title).toBe(WORKING);
    // Where he starts is in the role, so there is nothing more to say about the slot.
    expect(view.advice.best?.role).toMatch(/^Starts/);
    expect(view.advice.best?.reasons).toEqual([]);
    expect(view.advice.best?.tossUp).toBeNull();
  });

  it("says so on the card instead of the Updating line, and keeps the order of the list", () => {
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
    const line = screen.getByText(/Updating for the latest pick/);
    expect(line.getAttribute("data-quiet")).toBe("true");
  });

  /** The stale board where the first option was the last pick, with these positions for
   * the first option and the one after him. */
  function overtaken(first: string, next: string): DraftState {
    const [live] = demoMessages(demo({ picksMade: 30 })) as any[];
    const last = live.snapshot.picks.at(-1).player.playerKey;
    const before = structuredClone(
      demoMessages(demo({ picksMade: 29 })).find((m) => m.type === "advice"),
    ) as any;
    const options = before.advice.advice.options.filter((o: any) => o.playerId !== last);
    Object.assign(options[0], { position: first, playerId: last, name: "Gone" });
    Object.assign(options[1], { position: next, name: "Next", behindBest: 1 });
    Object.assign(options[2], { position: "WR", name: "Receiver", behindBest: 4 });
    before.advice.advice.options = options;
    const state = reduce(demoState({ picksMade: 29 }), { kind: "message", message: before });
    return reduce(state, { kind: "message", message: live });
  }

  it.each(["K", "DEF"])("never puts a %s first because the players above him went", (late) => {
    const advice = buildView(overtaken("RB", late), 7, NOW).advice;
    expect(advice.fresh).toBe(false);
    expect(advice.best?.name).toBe("Receiver");
    expect(advice.others.find((row) => row.name === "Next")?.behind).toBeNull();
  });

  it("keeps the order where a runner is next, or where a defense led the answer", () => {
    expect(buildView(overtaken("RB", "RB"), 7, NOW).advice.best?.name).toBe("Next");
    expect(buildView(overtaken("DEF", "K"), 7, NOW).advice.best?.name).toBe("Next");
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

describe("reasonsFor: 'nothing better is at risk'", () => {
  const best = option({ stays: 0.97 });
  const sentence = "The order barely matters";

  it("is said only when each of the next four is likely to last too", () => {
    const likely = [0.65, 0.9, 0.7, 0.99].map((stays) => option({ stays }));
    expect(
      reasonsFor(best, likely[0], true, "5.02", null, [], false, { rest: likely })[0],
    ).toContain(sentence);
    const risky = [option({ stays: 0.9 }), option({ stays: 0.09 }), option({ stays: 0.9 })];
    const words = reasonsFor(best, risky[0], true, "5.02", null, [], false, { rest: risky })[0];
    expect(words).toBe("97% likely to last to 5.02, but still the best value.");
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
    expect(first).toContain("but still the best value");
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
    expect(button.getAttribute("aria-label")).toBe("Handcuff: You're up: Trey McBride. Open panel");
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

// Two picks in a row: nobody else picks between them, so "the following pick" says 100% (#3073).
describe("who lasts at two picks in a row", () => {
  /** The demo's board with its availability report changed. */
  function reported(change: (report: any) => void, picksMade = 30): DraftState {
    const state = demoState({ picksMade });
    const report = structuredClone(state.report) as any;
    change(report);
    return { ...state, report };
  }

  /** Chances of 1, 0.99... at the following pick and 0.4 at the one after. */
  const pair = (over: object) => (report: any) => {
    Object.assign(report, over);
    for (const player of report.players) Object.assign(player, { pFollowing: 1, pAfter: 0.4 });
  };
  const odds = (state: DraftState) => buildView(state, 7, NOW).odds;
  const chances = (state: DraftState) => new Set(odds(state).rows.map((row) => row.following));

  it("shows the pick after both, on the first of the pair", () => {
    const state = reported(
      pair({ picksBeforeNext: 0, picksBeforeFollowing: 0, followingPickNo: 32, afterPickNo: 49 }),
    );
    expect(odds(state).followingLabel).toBe("5.01");
    expect(chances(state)).toEqual(new Set([0.4]));
  });

  it("shows it while waiting for the pair too", () => {
    const state = reported(
      pair({ picksBeforeNext: 3, picksBeforeFollowing: 3, afterPickNo: 49, onTheClock: false }),
    );
    expect(odds(state).followingLabel).toBe("5.01");
    expect(chances(state)).toEqual(new Set([0.4]));
  });

  it("has nothing to say at the last pair of the draft", () => {
    const state = reported(
      pair({ picksBeforeNext: 0, picksBeforeFollowing: 0, afterPickNo: null }),
    );
    expect(odds(state).followingLabel).toBeNull();
    expect(chances(state)).toEqual(new Set([null]));
  });

  it("goes by the picks of others, not the pick numbers", () => {
    // A traded pick or a kept player's place stands between: still in a row.
    const state = reported(
      pair({ picksBeforeNext: 0, picksBeforeFollowing: 0, followingPickNo: 34, afterPickNo: 49 }),
    );
    expect(odds(state).followingLabel).toBe("5.01");
  });

  it.each([
    ["an ordinary seat", { picksBeforeNext: 0, picksBeforeFollowing: 5, followingPickNo: 36 }],
    // The second of the pair: the next one after it is a real turn again.
    [
      "the second of the pair",
      { picksBeforeNext: 0, picksBeforeFollowing: 18, followingPickNo: 36 },
    ],
    [
      "an older answer",
      { picksBeforeNext: 0, picksBeforeFollowing: 0, followingPickNo: 36, afterPickNo: undefined },
    ],
  ])("is unchanged for %s", (_, over) => {
    const state = reported(pair({ afterPickNo: 49, ...over }));
    expect(odds(state).followingLabel).toBe("3.12");
    expect(chances(state)).toEqual(new Set([1]));
  });
});
