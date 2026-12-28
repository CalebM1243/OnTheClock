/** What runs beside the practice board: "Finish for me", drafting with the advice hidden, and
 * the finished draft that is kept. Each turn is played once, and counted once. */
import { act, cleanup, render, renderHook } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { AuctionOut, DraftReport, TeamReport } from "../src/core/api.gen";
import { buildView, type PanelView } from "../src/core/view";
import type { TextStore } from "../src/dashboard/remembered";
import { useAlone, withChoice, type Top } from "../src/practice/alone";
import {
  advisedBid,
  Autopilot,
  GAVE_UP,
  GIVE_UP_MS,
  nextMove,
  nextSkip,
  NO_NUMBER_MS,
  PACE_MS,
  withinReach,
} from "../src/practice/Autopilot";
import type { Sender } from "../src/practice/Board";
import { DEFAULT_SETTINGS, type Client, type PracticeState } from "../src/practice/load";
import { freshLast, loadLast, loadPast, saveLast } from "../src/practice/past-list";
import { Tell, useSession, type Told } from "../src/practice/session";
import { auctionState, demoState, NOW } from "./helpers";

const id = (n: number): string => `practice-${n.toString(16).padStart(32, "0")}`;
const API = {} as Client;
const RUN: Sender["send"] = () => undefined;

const pick = (pickNo: number, name = `P${pickNo}`) => ({
  pickNo,
  round: Math.ceil(pickNo / 12),
  team: "You",
  isYou: true,
  kept: false,
  name,
  position: "RB",
  price: null,
  playerId: name,
  nflTeam: null,
});
const AUCTION: AuctionOut = {
  budget: 200,
  budgetLeft: 112,
  maxBid: 100,
  spotsLeft: 13,
  phase: "bid",
  block: { playerId: "a2", name: "Player a2", position: "RB", nflTeam: "SF", nominator: "T1" },
  lastSale: null,
};
function state(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: id(1),
    slot: 7,
    managerId: "m7",
    teams: 12,
    rounds: 16,
    picksMade: 30,
    totalPicks: 192,
    complete: false,
    yourTurn: true,
    clock: { pickNo: 31, round: 3, roundPick: 7, slot: 7, managerId: "m7" },
    mine: [],
    auction: null,
    byHand: false,
    ...extra,
  } as PracticeState;
}
const inAuction = (more: Partial<AuctionOut> = {}, extra: Partial<PracticeState> = {}) =>
  state({ clock: null, yourTurn: false, auction: { ...AUCTION, ...more }, ...extra });

const SNAKE = buildView(demoState({ picksMade: 30 }), 7, NOW);
function upFor(extra: object | null, advice: Partial<PanelView["advice"]> = {}): PanelView {
  const view = buildView(auctionState(), 7, NOW);
  const onBlock = extra === null ? null : { playerId: "a2", verdict: "bid", bidUpTo: 30, ...extra };
  return {
    ...view,
    advice: { ...view.advice, auction: { ...view.advice.auction, onBlock }, ...advice },
  } as unknown as PanelView;
}

function memory(): TextStore {
  const kept = new Map<string, string>();
  return { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => void kept.set(k, v) };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

describe("the bid the panel advises", () => {
  it("is none while the panel's answer is old or not ready, or nobody is up", () => {
    const draft = inAuction();
    expect(advisedBid(upFor({}), draft)).toBe(30);
    expect(advisedBid(upFor({}, { fresh: false }), draft)).toBeNull();
    expect(advisedBid(upFor({}, { status: "pending" }), draft)).toBeNull();
    expect(advisedBid(upFor({}), inAuction({ block: null }))).toBeNull();
    expect(advisedBid(upFor({}), state())).toBeNull();
    expect(advisedBid(SNAKE, draft)).toBeNull();
    expect(advisedBid(upFor({ bidUpTo: null }), draft)).toBe(0);
  });

  it("is out of reach at nothing, whatever the price", () => {
    expect(withinReach(upFor({ bidUpTo: 0, likelyPrice: null }), inAuction())).toBe(false);
    expect(withinReach(upFor({ bidUpTo: 1, likelyPrice: 1 }), inAuction())).toBe(true);
    expect(withinReach(upFor({ playerId: "zz", likelyPrice: 1 }), inAuction())).toBe(false);
  });
});

describe("the next move of Finish for me", () => {
  it("is none in a finished draft, or before the panel knows of the last pick", () => {
    expect(nextMove(API, SNAKE, state({ complete: true }), 30)).toBeNull();
    expect(nextMove(API, SNAKE, state(), 29)).toBeNull();
    expect(nextMove(API, upFor({}), inAuction(), 29)).toBeNull();
    expect(nextMove(API, upFor({}), inAuction({}, { complete: true }), 30)).toBeNull();
    expect(nextMove(API, upFor({}), inAuction({ phase: "between" as "bid" }), 30)).toBeNull();
  });

  it("has a key for each turn, and waits longer for a number on its way", () => {
    expect(nextMove(API, SNAKE, state(), 30)?.key).toBe("30 pick");
    expect(nextMove(API, upFor({ likelyPrice: 20 }), inAuction(), 30)).toMatchObject({
      key: "30 bid",
    });
    expect(nextMove(API, upFor({ likelyPrice: 20 }), inAuction(), 30)).not.toHaveProperty("after");
    const none = { verdict: "letGo", bidUpTo: null, likelyPrice: null };
    expect(nextMove(API, upFor(none), inAuction(), 30)?.after).toBe(NO_NUMBER_MS);
    expect(nextMove(API, upFor({ ...none, likelyPrice: 4 }), inAuction(), 30)).not.toHaveProperty(
      "after",
    );
  });

  it("sends the panel's own number, player and most", async () => {
    const sent: unknown[] = [];
    const api: Client = {
      baseUrl: "https://otc.example",
      token: "",
      fetch: (url, init) => {
        sent.push([url.split("/").at(-1), JSON.parse(init.body ?? "null")]);
        return Promise.resolve({ status: 200, json: () => Promise.resolve({}) });
      },
    };
    await nextMove(api, upFor({}), inAuction(), 30)?.call?.();
    await nextMove(api, upFor(null), inAuction({ phase: "nominate", block: null }), 30)?.call?.();
    await nextMove(api, SNAKE, state(), 30)?.call?.();
    expect(sent).toEqual([
      ["bid", { maxBid: 30 }],
      ["nominate", { playerId: "a2", maxBid: 30 }],
      ["pick", { playerId: SNAKE.advice.best?.playerId.replace("sleeper:", "") }],
    ]);
  });
});

describe("the next move of Skip ahead", () => {
  it("is none outside an auction under way", () => {
    expect(nextSkip(API, SNAKE, state(), 30, 0)).toBeNull();
    expect(nextSkip(API, upFor({}), inAuction({}, { complete: true }), 30, 30)).toBeNull();
    expect(nextSkip(API, upFor({}), inAuction({ phase: "between" as "bid" }), 30, 30)).toBeNull();
  });

  it("passes at once on the player it was pressed for, before the panel has an answer", () => {
    expect(nextSkip(API, upFor(null), inAuction(), 12, 30)?.key).toBe("30 pass");
    expect(nextSkip(API, upFor(null), inAuction(), 30, 20)).toBeNull();
  });

  it("ends at once on the person's own turn", () => {
    const over = nextSkip(API, upFor(null), inAuction({ phase: "nominate", block: null }), 30, 20);
    expect(over).toEqual({ key: "30 over", call: null, after: 0 });
  });
});

describe("the one at the wheel", () => {
  function pilot(extra: object = {}) {
    const calls = { onSend: vi.fn(), onStop: vi.fn(), onArrive: vi.fn() };
    const at = (more: object = {}) => (
      <Autopilot
        api={API}
        mode="finish"
        from={-1}
        draft={state()}
        view={SNAKE}
        boardPicks={30}
        busy={false}
        {...calls}
        {...extra}
        {...more}
      />
    );
    const { rerender } = render(at());
    return { ...calls, now: (more: object = {}) => rerender(at(more)) };
  }

  it("plays the same turn again only after it was stopped and started", async () => {
    const { onSend, now } = pilot();
    await wait(PACE_MS);
    now({ mode: null });
    await wait(PACE_MS);
    now();
    await wait(PACE_MS);
    expect(onSend).toHaveBeenCalledTimes(2);
  });

  it("sends nothing while a pick is out, and starts its wait over after it", async () => {
    const { onSend, now } = pilot({ busy: true });
    await wait(PACE_MS * 2);
    expect(onSend).not.toHaveBeenCalled();
    now({ busy: false });
    await wait(PACE_MS - 1);
    expect(onSend).not.toHaveBeenCalled();
    await wait(1);
    expect(onSend).toHaveBeenCalledOnce();
  });

  it("goes on to each new turn, and gives up only on one that never comes", async () => {
    const { onSend, onStop, now } = pilot();
    await wait(GIVE_UP_MS - 1);
    // The next pick is in just in time: the wait for advice starts over with it.
    now({ draft: state({ picksMade: 31 }) });
    await wait(GIVE_UP_MS - 1);
    expect(onStop).not.toHaveBeenCalled();
    expect(onSend).toHaveBeenCalledOnce();
    await wait(1);
    expect(onStop).toHaveBeenCalledWith(GAVE_UP);
  });

  it("does not give up on a draft that is over, or when it is off", async () => {
    const over = pilot({ draft: state({ complete: true }) });
    const off = pilot({ mode: null });
    await wait(GIVE_UP_MS * 2);
    expect(over.onStop).not.toHaveBeenCalled();
    expect(off.onStop).not.toHaveBeenCalled();
  });
});

describe("a choice made on one's own", () => {
  const top = (picksMade: number): Top => ({ picksMade, playerId: "P7", name: "P7" });
  const CHOICE = { pickNo: 7, at: "1.07", you: "P7", top: "P7", same: true };

  it("keeps those still on the team, and adds only the newest", () => {
    const team = state({ mine: [pick(7), pick(18)] });
    expect(withChoice([CHOICE], team, top(17))).toEqual([
      CHOICE,
      { pickNo: 18, at: "2.06", you: "P18", top: "P7", same: false },
    ]);
    expect(withChoice([CHOICE], state({ mine: [pick(18)] }), null)).toEqual([]);
    expect(withChoice([CHOICE], team, top(6))).toEqual([CHOICE]);
  });

  interface Props {
    readonly d: PracticeState;
    readonly t: Top | null;
    readonly finishing?: boolean;
  }
  const alone = (store: TextStore, start: Props) =>
    renderHook(({ d, t, finishing = false }: Props) => useAlone(store, d, t, finishing), {
      initialProps: start,
    });

  it("is taken out again when the pick is taken back", () => {
    const store = memory();
    saveLast(store, { ...freshLast(id(1), DEFAULT_SETTINGS, true), helped: 1 });
    const hook = alone(store, { d: state(), t: top(6) });
    expect(hook.result.current).toMatchObject({ on: true, can: true });
    hook.rerender({ d: state({ mine: [pick(7)] }), t: null });
    expect(loadLast(store, id(1))).toMatchObject({
      choices: [CHOICE],
      helped: 1,
      settings: DEFAULT_SETTINGS,
    });
    hook.rerender({ d: state(), t: null });
    expect(loadLast(store, id(1))?.choices).toEqual([]);
  });

  it("is never made from the team of another draft", () => {
    const store = memory();
    saveLast(store, freshLast(id(1), null, true));
    const hook = alone(store, { d: state(), t: top(6) });
    hook.rerender({ d: state({ draftId: id(2), mine: [pick(7)] }), t: null });
    expect(loadLast(store, id(2))).toBeNull();
    expect(loadLast(store, id(1))?.choices).toEqual([]);
  });

  it("turns off again, and says so to the next draft", () => {
    const store = memory();
    saveLast(store, freshLast(id(1), DEFAULT_SETTINGS, true));
    const hook = alone(store, { d: state(), t: null });
    void act(() => hook.result.current.set(false));
    expect(hook.result.current.on).toBe(false);
    expect(loadLast(store, id(1))).toEqual(freshLast(id(1), DEFAULT_SETTINGS, false));
    const none = alone(memory(), { d: state(), t: null });
    expect(none.result.current.on).toBe(false);
    void act(() => none.result.current.set(true));
    expect(none.result.current.on).toBe(true);
  });
});

describe("the page's session", () => {
  const report = (draftId: string, managerId = "m7", grade = "A"): DraftReport =>
    ({
      draftId,
      teams: [
        { managerId: "m1", grade: "D", powerRank: 12, playoffs: 0.1 },
        { managerId, grade, powerRank: 1, playoffs: 0.8 },
      ] as unknown as TeamReport[],
    }) as unknown as DraftReport;
  const NOTHING: Told = { snapshot: null, report: null, noReport: false, bid: null, top: null };

  function page(start: PracticeState, store = memory()) {
    let problem: string | null = null;
    const setProblem = vi.fn((p: string | null) => void (problem = p));
    const hook = renderHook(
      ({ d }: { d: PracticeState }) =>
        useSession(store, d, { busy: false, problem, setProblem, send: RUN }),
      { initialProps: { d: start } },
    );
    const now = () => hook.result.current;
    return {
      store,
      setProblem,
      now,
      draft: (d: PracticeState) => hook.rerender({ d }),
      fail: (words: string, d: PracticeState) => {
        problem = words;
        hook.rerender({ d });
      },
      tell: (told: Partial<Told>) => void act(() => now().tell({ ...NOTHING, ...told })),
      do: (what: () => void) => void act(what),
    };
  }

  it("clears an old problem and remembers where it was started", () => {
    const p = page(inAuction());
    p.do(() => p.now().auto.skip());
    expect(p.setProblem).toHaveBeenCalledWith(null);
    expect(p.now().auto).toMatchObject({ on: true, mode: "skip", from: 30, skipped: null });
    p.draft(inAuction({}, { picksMade: 33 }));
    p.do(() => p.now().auto.arrive());
    expect(p.now().auto).toMatchObject({ on: false, mode: null, skipped: { from: 30, to: 33 } });
    p.do(() => p.now().auto.start());
    expect(p.now().auto).toMatchObject({ on: true, mode: "finish", from: 33, skipped: null });
  });

  it("stops with a reason to say, or without one when the person stopped it", () => {
    const p = page(state());
    p.do(() => p.now().auto.start());
    p.setProblem.mockClear();
    p.do(() => p.now().auto.stop(null));
    expect(p.now().auto.on).toBe(false);
    expect(p.setProblem).not.toHaveBeenCalled();
    p.do(() => p.now().auto.start());
    p.do(() => p.now().auto.stop("why"));
    expect(p.setProblem).toHaveBeenLastCalledWith("why");
  });

  it("stops by itself when the server turns a pick down, when the draft is over, and in the next one", () => {
    const refused = page(state());
    refused.do(() => refused.now().auto.start());
    refused.fail("He is gone.", state());
    expect(refused.now().auto.on).toBe(false);
    const over = page(state());
    over.do(() => over.now().auto.start());
    over.draft(state({ complete: true }));
    expect(over.now().auto.on).toBe(false);
    const other = page(state());
    other.do(() => other.now().auto.start());
    other.tell({ noReport: true });
    other.draft(state({ draftId: id(2) }));
    expect(other.now().auto.on).toBe(false);
    expect(other.now().told).toEqual(NOTHING);
  });

  it("counts the players picked for the person, not their own, and never more than they have", () => {
    const store = memory();
    saveLast(store, freshLast(id(1), DEFAULT_SETTINGS));
    const p = page(state({ mine: [pick(7)] }), store);
    const helped = () => loadLast(store, id(1))?.helped;
    p.draft(state({ mine: [pick(7), pick(18)] }));
    expect(helped()).toBe(0);
    p.do(() => p.now().auto.start());
    expect(helped()).toBe(0);
    p.draft(state({ mine: [pick(7), pick(18), pick(31)] }));
    p.draft(state({ mine: [pick(7), pick(18), pick(31), pick(42)] }));
    expect(helped()).toBe(2);
    p.do(() => p.now().auto.stop(null));
    p.draft(state({ mine: [pick(7), pick(18), pick(31), pick(42), pick(55)] }));
    expect(helped()).toBe(2);
    p.draft(state({ mine: [pick(7), pick(18)] }));
    expect(helped()).toBe(2);
    p.draft(state({ mine: [pick(7)] }));
    expect(helped()).toBe(1);
    expect(loadLast(store, id(1))?.settings).toEqual(DEFAULT_SETTINGS);
  });

  it("keeps a finished draft once its own report is in, with the person's own team", () => {
    const store = memory();
    saveLast(store, { ...freshLast(id(1), DEFAULT_SETTINGS), helped: 2 });
    const p = page(state({ complete: true, mine: [pick(7)] }), store);
    expect(p.now().result).toBeNull();
    p.tell({ report: report(id(2)) });
    expect(loadPast(store)).toEqual([]);
    p.tell({ report: report(id(1), "somebody else") });
    expect(loadPast(store)).toEqual([]);
    p.tell({ report: report(id(1)) });
    expect(p.now().result).toMatchObject({ draftId: id(1), grade: "A", rank: 1, helped: 2 });
    expect(p.now().past).toHaveLength(1);
    expect(loadPast(store)).toEqual(p.now().past);
    expect(loadPast(store)[0]?.at).toBe(Date.now());
  });

  it("keeps none while the draft goes on, nor one entered by hand", () => {
    for (const start of [state(), state({ complete: true, byHand: true })]) {
      const p = page(start);
      p.tell({ report: report(id(1)) });
      expect(p.now().result).toBeNull();
      expect(loadPast(p.store)).toEqual([]);
    }
  });
});

describe("what the panel's channel passes on", () => {
  it("is told when it changes, not at every drawing", () => {
    const told: Told[] = [];
    const onTell = (t: Told) => void told.push(t);
    const at = (draft: PracticeState, view = SNAKE, live = demoState({ picksMade: 30 })) => (
      <Tell view={view} state={live} draft={draft} onTell={onTell} />
    );
    const live = demoState({ picksMade: 30 });
    const { rerender } = render(at(state(), SNAKE, live));
    rerender(at(state(), { ...SNAKE }, live));
    expect(told).toHaveLength(1);
    const best = SNAKE.advice.best!;
    expect(told[0]).toMatchObject({
      snapshot: live.live?.snapshot,
      report: null,
      noReport: false,
      bid: null,
      top: { picksMade: 30, playerId: best.playerId.replace("sleeper:", ""), name: best.name },
    });
    rerender(at(state({ yourTurn: false }), SNAKE, live));
    expect(told).toHaveLength(2);
    expect(told[1]?.top).toBeNull();
  });

  it("has the bid, and no first choice, in an auction", () => {
    const told: Told[] = [];
    const live = auctionState();
    const onTell = (t: Told) => void told.push(t);
    render(<Tell view={upFor({})} state={live} draft={inAuction()} onTell={onTell} />);
    render(
      <Tell
        view={upFor(null)}
        state={live}
        draft={inAuction({ phase: "nominate", block: null })}
        onTell={onTell}
      />,
    );
    expect(told.map((t) => [t.bid, t.top])).toEqual([
      [30, null],
      [null, null],
    ]);
  });
});
