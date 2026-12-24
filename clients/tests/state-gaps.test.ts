/**
 * Draft-night gaps in what the panel keeps from the server (found by breaking the code
 * on purpose): when a new board means "a different feed, forget the old answers", when
 * the person's word on a team is kept, what counts as the first choice shown, which
 * player is called gone, and how a late auction frame is treated.
 */
import { describe, expect, it } from "vitest";

import type { ChannelMessage } from "../src/core/messages";
import {
  EMPTY_STATE,
  SLEEPER_LAG_SAMPLES,
  aheadOfSleeper,
  reduce,
  type DraftState,
} from "../src/core/state";
import { demoMessages, demoNews } from "../src/demo/scenario";
import { demo, demoState } from "./helpers";

type Live = Extract<ChannelMessage, { type: "live" }>;
type Advice = Extract<ChannelMessage, { type: "advice" }>;
type Availability = Extract<ChannelMessage, { type: "availability" }>;

const pick = <T extends ChannelMessage["type"]>(made: number, type: T, version?: number) =>
  structuredClone(
    demoMessages(demo({ picksMade: made, ...(version === undefined ? {} : { version }) })).find(
      (m) => m.type === type,
    ),
  ) as Extract<ChannelMessage, { type: T }>;
const say = (state: DraftState, message: ChannelMessage, heardAt?: number): DraftState =>
  reduce(state, { kind: "message", message, ...(heardAt === undefined ? {} : { heardAt }) });

describe("a board from another feed or another draft", () => {
  const told = (state: DraftState): DraftState =>
    reduce(reduce(say(state, demoNews(pick(30, "advice"))), { kind: "saying", slot: 3 }), {
      kind: "said",
      teams: [{ slot: 3, presence: "autopick" }],
    });

  it("forgets the old answers when the version goes back, and keeps the news of the same draft", () => {
    const state = told(demoState({ picksMade: 30 }));
    expect(state.said).not.toBeNull();
    expect(Object.keys(state.news)).not.toEqual([]);
    const again = say(state, pick(10, "live"));
    expect(again.live?.snapshot.version).toBe(10);
    expect(again).toMatchObject({
      report: null,
      advice: null,
      said: null,
      saidAt: null,
      firstShown: null,
      gone: null,
    });
    expect(Object.keys(again.news)).toEqual(Object.keys(state.news));
  });

  it("forgets the news too for a different draft, and not for a newer board of the same one", () => {
    const state = told(demoState({ picksMade: 30 }));
    const other = pick(31, "live");
    (other.snapshot.context as { draftId: string }).draftId = "999";
    expect(say(state, other).news).toEqual({});
    const later = say(state, pick(31, "live"));
    expect(later.report).not.toBeNull();
    expect(later.advice).not.toBeNull();
    expect(later.said).not.toBeNull();
  });

  it("keeps the same version as a newer board, not a restart", () => {
    const state = demoState({ picksMade: 30 });
    expect(say(state, pick(30, "live")).advice).not.toBeNull();
  });
});

describe("the person's word on a team", () => {
  it("is held one at a time, ignored when none is on its way, and kept with the board it answered", () => {
    const state = demoState({ picksMade: 30 });
    const none = reduce(state, { kind: "said", teams: [{ slot: 3, presence: "autopick" }] });
    expect(none.said).toBeNull();
    const first = reduce(state, { kind: "saying", slot: 3 });
    expect(reduce(first, { kind: "saying", slot: 4 }).saying).toBe(3);
    const done = reduce(first, { kind: "said", teams: [{ slot: 3, presence: "autopick" }] });
    expect(done).toMatchObject({
      said: { 3: "autopick" },
      saidAt: 30,
      saying: null,
      sayProblem: null,
    });
    expect(reduce(first, { kind: "sayFailed", detail: "no" })).toMatchObject({
      saying: null,
      sayProblem: "no",
    });
    expect(reduce(EMPTY_STATE, { kind: "saying", slot: 3 })).toMatchObject({ saying: 3 });
    const noBoard = reduce(reduce(EMPTY_STATE, { kind: "saying", slot: 3 }), {
      kind: "said",
      teams: [{ slot: 3, presence: "autopick" }],
    });
    expect(noBoard.saidAt).toBeNull();
  });

  it("is replaced by a prediction worked out after it, and not by one before or at it", () => {
    let state = reduce(demoState({ picksMade: 30 }), { kind: "saying", slot: 3 });
    state = reduce(state, { kind: "said", teams: [{ slot: 3, presence: "autopick" }] });
    const report = (version: number): Availability => {
      const message = pick(30, "availability");
      (message.report as { engineVersion: number }).engineVersion = version;
      return message;
    };
    expect(say(state, report(29)).said).not.toBeNull();
    expect(say(state, report(30)).said).not.toBeNull();
    const newer = say(state, report(31));
    expect(newer.said).toBeNull();
    expect(newer.saidAt).toBeNull();
    expect(newer.report?.engineVersion).toBe(31);
    // With no word said, a report just replaces the last.
    expect(say(demoState({ picksMade: 30 }), report(31)).said).toBeNull();
  });
});

describe("a report that could not be made", () => {
  it("clears the predictions, says why, and a report already in hand stays", () => {
    const state = demoState({ picksMade: 30 });
    const none = say(state, { type: "unavailable", detail: "no model" });
    expect(none).toMatchObject({ report: null, noReport: "no model" });
    expect(say(none, pick(30, "availability")).noReport).toBeNull();
    const noAdvice = say(state, { type: "adviceUnavailable", detail: "no advice" });
    expect(noAdvice).toMatchObject({ advice: null, noAdvice: "no advice" });
    const served = { type: "reportUnavailable", detail: "late" } as ChannelMessage;
    expect(say(state, served).noDraftReport).toBe("late");
    const withReport = { ...state, draftReport: {} as DraftState["draftReport"] };
    expect(say(withReport as DraftState, served).noDraftReport).toBeNull();
  });
});

describe("the first choice shown on the clock", () => {
  const onClock = (made: number, edit: (m: Advice) => void = () => undefined): Advice => {
    const message = pick(made, "advice");
    edit(message);
    return message;
  };

  it("is kept for the same pick, replaced by another pick, and left alone off the clock", () => {
    // 10 teams, the person is 7th: 6 picks made means pick 7 is theirs.
    const first = say(demoState({ picksMade: 6 }), onClock(6));
    expect(first.firstShown).toMatchObject({ pickNo: 7 });
    const name = first.firstShown?.playerId;
    const changed = onClock(6, (m) => {
      const options = m.advice.advice.options;
      (m.advice.advice as { options: unknown }).options = [
        options[1],
        options[0],
        ...options.slice(2),
      ];
    });
    expect(say(first, changed).firstShown?.playerId).toBe(name); // same pick: not replaced
    // The person's next turn (pick 31) is another pick on the clock.
    const next = say(first, onClock(30));
    expect(next.firstShown).toMatchObject({ pickNo: 31 });
    // Advice that is not for the clock (between turns) changes nothing.
    const between = pick(10, "advice");
    expect(between.advice.onTheClock).toBe(false);
    expect(say(first, between).firstShown).toBe(first.firstShown);
    // No options at all: nothing.
    const empty = onClock(6, (m) => {
      (m.advice.advice as { options: unknown }).options = [];
    });
    expect(say(say(EMPTY_STATE, pick(6, "live")), empty).firstShown).toBeNull();
  });

  it("is not taken from the answer given while the whole-draft check still runs", () => {
    const pending = onClock(6, (m) => {
      (m as { planPending?: boolean }).planPending = true;
    });
    expect(say(say(EMPTY_STATE, pick(6, "live")), pending).firstShown).toBeNull();
    const settled = onClock(6, (m) => {
      (m as { planPending?: boolean }).planPending = false;
    });
    expect(say(say(EMPTY_STATE, pick(6, "live")), settled).firstShown).not.toBeNull();
  });
});

describe("the player called gone from the between-turns list", () => {
  const BEFORE = 26;
  const live = (made: number, take: (index: number) => number | null): Live => {
    const message = pick(made, "live");
    const advice = pick(BEFORE, "advice").advice.advice.options;
    (message.snapshot as { picks: unknown }).picks = message.snapshot.picks.map((p, i) => {
      const which = take(i);
      const option = which === null ? undefined : advice[which];
      return option === undefined
        ? p
        : {
            ...p,
            player: {
              ...p.player,
              platformId: option.playerId,
              playerKey: `sleeper:${option.playerId}`,
              name: option.name,
            },
          };
    });
    return message;
  };
  const before = (): DraftState => say(demoState({ picksMade: BEFORE }), pick(BEFORE, "advice"));
  const options = () => pick(BEFORE, "advice").advice.advice.options;

  it("is the first on the list only, even when another player goes first", () => {
    // Pick 27 takes the second on the list: not "gone".
    expect(
      say(
        before(),
        live(27, (i) => (i === 26 ? 1 : null)),
      ).gone,
    ).toBeNull();
    // Pick 27 takes the second, pick 28 the first: the first is gone, at 28.
    const both = say(
      before(),
      live(28, (i) => (i === 26 ? 1 : i === 27 ? 0 : null)),
    );
    expect(both.gone).toMatchObject({ pickNo: 28, name: options()[0]?.name });
    // Pick 27 takes the first, pick 28 the second, who is then first on the list: gone at 28.
    const order = say(
      before(),
      live(28, (i) => (i === 26 ? 0 : i === 27 ? 1 : null)),
    );
    expect(order.gone).toMatchObject({ pickNo: 28, name: options()[1]?.name });
  });

  it("is not called after a pick the person made, nor for a pick that was already on the board", () => {
    const mine = demoState({ picksMade: BEFORE });
    const me = (mine.advice ?? say(mine, pick(BEFORE, "advice")).advice)!.advice.managerId;
    const message = live(27, (i) => (i === 26 ? 0 : null));
    const picks = message.snapshot.picks as unknown as { manager: { platformId: string } }[];
    picks[26] = { ...picks[26]!, manager: { ...picks[26]!.manager, platformId: me } };
    expect(say(before(), message).gone).toBeNull();
    // The same board again, with no new pick: what was said stays.
    const taken = say(
      before(),
      live(27, (i) => (i === 26 ? 0 : null)),
    );
    expect(taken.gone).not.toBeNull();
    expect(
      say(
        taken,
        live(27, (i) => (i === 26 ? 0 : null)),
      ).gone,
    ).toEqual(taken.gone);
  });

  it("is not called on the person's own turn", () => {
    const onClock = say(demoState({ picksMade: 6 }), pick(6, "advice"));
    expect(onClock.advice?.advice.onTheClock).toBe(true);
    const taken = say(onClock, pick(7, "live"));
    expect(taken.gone).toBeNull();
  });
});

describe("a late auction frame", () => {
  const news = (at: number, nominating?: number) => ({
    kind: "block" as const,
    news: { block: null, at, ...(nominating === undefined ? {} : { nominatingSlot: nominating }) },
  });

  it("does not bring back an earlier word on the block, and an equal time takes the newer", () => {
    const first = reduce(EMPTY_STATE, news(2_000, 1));
    expect(reduce(first, news(1_999, 2)).block?.nominatingSlot).toBe(1);
    expect(reduce(first, news(2_000, 2)).block?.nominatingSlot).toBe(2);
    expect(reduce(first, news(2_001, 2)).block?.nominatingSlot).toBe(2);
  });

  it("keeps the last few readings of the clocks, and the smallest is the figure", () => {
    let state = EMPTY_STATE;
    for (let i = 0; i < SLEEPER_LAG_SAMPLES + 2; i += 1) {
      state = reduce(state, { ...news(1_000 + i, 1), heardAt: 1_000 + i + 100 * (i + 1) });
    }
    expect(state.sleeperLag).toHaveLength(SLEEPER_LAG_SAMPLES);
    expect(state.sleeperLag[0]).toBe(300);
    expect(aheadOfSleeper(state)).toBe(300);
    expect(aheadOfSleeper(EMPTY_STATE)).toBe(0);
    // A late frame adds a reading even though it does not replace the block.
    const late = reduce(state, { ...news(1, 9), heardAt: 1_050 });
    expect(late.block).toBe(state.block);
    expect(late.sleeperLag).toHaveLength(SLEEPER_LAG_SAMPLES);
    expect(late.sleeperLag.at(-1)).toBe(1_049);
    expect(aheadOfSleeper(late)).toBe(400);
    // No time to compare, or no time from Sleeper: no reading.
    expect(reduce(EMPTY_STATE, news(2_000)).sleeperLag).toEqual([]);
    expect(reduce(EMPTY_STATE, { ...news(0), heardAt: 5 }).sleeperLag).toEqual([]);
    expect(reduce(EMPTY_STATE, { ...news(1), heardAt: 5 }).sleeperLag).toEqual([4]);
  });
});

describe("the connection after a stop that is not trouble", () => {
  it("counts a try after 'attempt 1' as the trouble that is on, and clears it for idle", () => {
    const lost = reduce(EMPTY_STATE, {
      kind: "status",
      status: { phase: "waiting", attempt: 1, retryInMs: 1, why: "", code: 1006 },
      at: 100,
    });
    const retry = reduce(lost, {
      kind: "status",
      status: { phase: "connecting", attempt: 1 },
      at: 200,
    });
    expect(retry.troubleSince).toBe(100);
    expect(
      reduce(retry, { kind: "status", status: { phase: "idle" }, at: 300 }).troubleSince,
    ).toBeNull();
    const stoppedOnPurpose = reduce(retry, {
      kind: "status",
      status: { phase: "stopped", reason: "stopped", detail: "" },
      at: 300,
    });
    expect(stoppedOnPurpose.troubleSince).toBeNull();
    for (const reason of ["unauthorized", "notFound", "refused", "unconfigured"] as const) {
      const status = { phase: "stopped", reason, detail: "" } as const;
      expect(reduce(EMPTY_STATE, { kind: "status", status, at: 5 }).troubleSince).toBe(5);
    }
  });
});
