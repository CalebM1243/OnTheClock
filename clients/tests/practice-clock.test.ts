/** The practice draft's clock as plain values (#3120): the count, the pauses, what is shown
 * of the other teams' picks, who is taken when the time runs out, and what is kept. */
import { describe, expect, it } from "vitest";

import type { TeamState } from "../src/core/api.gen";
import type { PlayerTag } from "../src/core/tags";
import { asShown, boardNow, withComing } from "../src/practice/as-shown";
import {
  ASLEEP_MS,
  bindClock,
  boardCame,
  clockReport,
  goOn,
  hold,
  keepRoom,
  leftOf,
  letGo,
  loadClock,
  look,
  openRoom,
  paceMs,
  ranOut,
  saveClock,
  secondsOf,
  showAll,
  showNext,
  usable,
  type BoardNow,
  type Room,
} from "../src/practice/clock";
import { clockOptions } from "../src/practice/ClockFields";
import type { PracticePlayer, PracticeState } from "../src/practice/load";
import { whoAtTimeOut } from "../src/practice/time-out";

const T = 1_000_000;

function memory(initial: Record<string, string> = {}) {
  const held = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
  };
}

/** Four teams, the person at spot 2: picks 2, 7, 10, 15. */
const board = (real: number, yours: number | null, mine: readonly number[] = []): BoardNow => ({
  draftId: "d1",
  real,
  yours,
  teams: 4,
  mine: new Map(mine.map((n) => [n, `P${n}`])),
});
const room = (more: Partial<Room> = {}): Room => ({
  draftId: "d1",
  seconds: 30,
  oneAtATime: true,
  shown: 1,
  real: 1,
  turn: null,
  leftMs: 0,
  endsAt: null,
  paused: null,
  out: null,
  taken: null,
  turns: [],
  ...more,
});
/** The person's turn at pick 2, its count just started. */
const onTurn = boardCame(room(), board(1, 2), T);

describe("the count", () => {
  it("starts when the turn is shown, not when the server has it", () => {
    let r = room({ shown: 0 });
    r = boardCame(r, board(1, 2), T);
    expect(r.turn).toBeNull();
    r = showNext(r, board(1, 2), T + 5_000);
    expect([r.turn, r.endsAt]).toEqual([2, T + 35_000]);
  });

  it("stands still while paused and goes on with what was left", () => {
    const held = hold(onTurn, "you", T + 12_000);
    expect(leftOf(held, T + 999_000)).toBe(18_000);
    const on = goOn(held, board(1, 2), T + 100_000);
    expect(on.endsAt).toBe(T + 118_000);
    expect(ranOut(on, T + 117_999)).toBe(false);
    expect(ranOut(on, T + 118_000)).toBe(true);
  });

  it("never runs out on a phone that slept: it waits with what was left before", () => {
    const awake = look(onTurn, T + 3_000, T + 3_250);
    expect(awake).toBe(onTurn);
    const slept = look(onTurn, T + 3_000, T + 3_000 + ASLEEP_MS + 1);
    expect([slept.paused, slept.leftMs]).toEqual(["away", 27_000]);
    expect(ranOut(slept, T + 900_000)).toBe(false);
  });

  it("holds while a pick is on its way, and a page that is left keeps its own reason", () => {
    const sending = hold(onTurn, "sending", T + 29_900);
    expect(ranOut(sending, T + 60_000)).toBe(false);
    expect(hold(sending, "away", T + 60_000).paused).toBe("away");
    expect(hold(hold(onTurn, "you", T), "away", T).paused).toBe("you");
  });

  it("shows whole seconds, the last one until it is over", () => {
    expect([secondsOf(30_000), secondsOf(29_999), secondsOf(1), secondsOf(0)]).toEqual([
      30, 30, 1, 0,
    ]);
  });
});

describe("the other teams' picks", () => {
  it("come one at a time after the person's own, which is there at once", () => {
    // Pick 2 was made; the server is at 6 already, the person is next at 7.
    let r = boardCame(onTurn, board(6, 7, [2]), T + 9_000);
    expect([r.shown, r.turn]).toEqual([2, null]);
    for (const shown of [3, 4, 5]) {
      r = showNext(r, board(6, 7, [2]), T + 20_000);
      expect([r.shown, r.turn]).toEqual([shown, null]);
    }
    r = showNext(r, board(6, 7, [2]), T + 20_000);
    expect([r.shown, r.turn, r.endsAt]).toEqual([6, 7, T + 50_000]);
  });

  it("are all there after Skip, also when paused", () => {
    const rolling = boardCame(onTurn, board(6, 7, [2]), T);
    const held = hold(rolling, "you", T);
    expect(showNext(held, board(6, 7, [2]), T)).toBe(held);
    const all = showAll(held, board(6, 7, [2]), T + 1_000);
    expect([all.shown, all.turn, all.paused]).toEqual([6, 7, null]);
  });

  it("don't wait for a kept player's pick", () => {
    const kept = { ...board(6, 7, [2]), kept: new Set([3, 5]) };
    const r = boardCame(onTurn, kept, T);
    expect(r.shown).toBe(3);
    expect(showNext(r, kept, T).shown).toBe(5);
  });

  it("come at once where that was chosen", () => {
    const r = boardCame({ ...onTurn, oneAtATime: false }, board(6, 7, [2]), T);
    expect([r.shown, r.turn]).toEqual([6, 7]);
  });

  it("show the draft's last picks too, with no count after them", () => {
    let r = boardCame(room({ shown: 14, real: 14, turn: 15 }), board(16, null, [15]), T);
    expect(r.shown).toBe(15);
    r = showNext(r, board(16, null, [15]), T);
    expect([r.shown, r.turn]).toEqual([16, null]);
  });

  it("take 1 to 3 seconds each, not all the same", () => {
    const paces = Array.from({ length: 60 }, (_, i) => paceMs(i + 1));
    expect(Math.min(...paces)).toBeGreaterThanOrEqual(1_000);
    expect(Math.max(...paces)).toBeLessThanOrEqual(3_000);
    expect(new Set(paces.map((ms) => Math.round(ms / 500))).size).toBeGreaterThan(3);
  });
});

describe("a pick taken back", () => {
  it("gives the turn all its time again and drops what was counted of it", () => {
    const out = { ...onTurn, out: 2 };
    const after = boardCame(out, board(6, 7, [2]), T + 30_000);
    expect(after.taken).toEqual({ pickNo: 2, name: "P2" });
    expect(after.turns).toEqual([{ pickNo: 2, round: 1, seconds: 30, out: true }]);
    const back = boardCame(after, board(1, 2), T + 40_000);
    expect(back).toMatchObject({ shown: 1, turn: 2, endsAt: T + 70_000, taken: null, turns: [] });
  });
});

describe("Finish for me", () => {
  it("shows everything and counts nothing", () => {
    const r = letGo(boardCame(onTurn, board(6, 7, [2]), T));
    expect([r.shown, r.turn, r.endsAt]).toEqual([6, null, null]);
    expect(letGo(boardCame(r, board(9, 10, [2, 7]), T)).turns).toHaveLength(1);
  });
});

describe("the report's line", () => {
  const turn = (seconds: number, round = 1, out = false) => ({
    pickNo: round,
    round,
    seconds,
    out,
  });
  it("says the average, the most and when the time ran out", () => {
    expect(clockReport([])).toBeNull();
    expect(clockReport([turn(4), turn(78, 7, true)])).toBe(
      "You used 41 seconds a pick on average, 78 at most. The clock ran out once, in round 7.",
    );
    expect(clockReport([turn(1)])).toBe(
      "You used 1 second a pick on average, 1 at most. The clock never ran out.",
    );
    const twice = [turn(30, 2, true), turn(30, 5, true)];
    expect(clockReport(twice)).toContain("ran out twice, in rounds 2 and 5.");
    expect(clockReport([...twice, turn(30, 9, true)])).toContain(
      "ran out 3 times, in rounds 2, 5 and 9.",
    );
  });
});

describe("what this browser keeps", () => {
  it("has the choice for the next draft, and starts it at once", () => {
    const store = memory();
    saveClock(store, { seconds: 90, oneAtATime: true });
    bindClock(store, board(1, 2));
    expect(openRoom(store, board(1, 2), T)).toMatchObject({ seconds: 90, shown: 0, paused: null });
    bindClock(store, { ...board(1, 2), draftId: "d2" });
    expect(openRoom(store, board(1, 2), T)).toBeNull();
    expect(loadClock(store)).toEqual({ seconds: 90, oneAtATime: true });
  });

  it("has no clock where none was chosen, or for a draft it doesn't know", () => {
    const store = memory();
    bindClock(store, board(1, 2));
    expect(openRoom(store, board(1, 2), T)).toBeNull();
    expect(
      openRoom(memory({ "ontheclock.practice.clock.v1": "{oops" }), board(1, 2), T),
    ).toBeNull();
  });

  it("starts from the board where a draft goes back to a pick", () => {
    const store = memory();
    saveClock(store, { seconds: 30, oneAtATime: true });
    bindClock(store, board(6, 7, [2]));
    expect(openRoom(store, board(6, 7, [2]), T)).toMatchObject({ shown: 6, turn: 7, paused: null });
  });

  it("waits for the person after a reload, with the time that was left", () => {
    const store = memory();
    saveClock(store, { seconds: 30, oneAtATime: true });
    keepRoom(store, hold(onTurn, "away", T + 10_000));
    expect(openRoom(store, board(1, 2), T + 99_000)).toMatchObject({
      paused: "away",
      turn: 2,
      leftMs: 20_000,
      endsAt: null,
    });
    // The pick was made and its answer never came: the board says so.
    expect(openRoom(store, board(6, 7, [2]), T)).toMatchObject({ paused: "away", shown: 6 });
    expect(openRoom(store, board(16, null, [2]), T)).toMatchObject({ paused: null, shown: 16 });
  });

  it("offers a league's own time first, unless it is hours", () => {
    expect(clockOptions(90, null).map(([, words]) => words)).toEqual([
      "Off",
      "90 seconds, as in your league",
      "30 seconds",
      "60 seconds",
      "120 seconds",
    ]);
    expect(clockOptions(28_800, null)).toHaveLength(5);
    expect(clockOptions(null, 75).map(([value]) => value)).toEqual([
      "",
      "30",
      "60",
      "75",
      "90",
      "120",
    ]);
    expect([usable(0), usable(undefined), usable(45)]).toEqual([null, null, 45]);
  });
});

const player = (playerId: string, position: string, adp: number | null = null): PracticePlayer => ({
  playerId,
  name: `N${playerId}`,
  position,
  nflTeam: "SF",
  adp,
});
const team = (more: Partial<TeamState>): TeamState =>
  ({
    openSlots: { RB: 1, BN: 3 },
    openStarters: 1,
    rosterSpotsLeft: 4,
    positionCounts: { QB: 1 },
    ...more,
  }) as TeamState;
const tags = (...list: readonly PlayerTag[]) => new Map(list.map((t) => [t.playerId, t]));
const NONE = tags();

describe("who is taken when the time runs out", () => {
  const left = [player("1", "QB"), player("2", "WR"), player("3", "RB"), player("4", "K")];
  it("is the first left on the person's own list, in its own order", () => {
    const mine = tags(
      { playerId: "sleeper:9", tag: "target", note: "", place: 0 },
      { playerId: "sleeper:3", tag: "watch", note: "", place: 2 },
      { playerId: "sleeper:4", tag: "target", note: "", place: 1 },
      { playerId: "sleeper:1", tag: "avoid", note: "" },
    );
    expect(whoAtTimeOut(left, mine, team({}))?.playerId).toBe("4");
  });

  it("is else the next by usual pick who fits: no second quarterback", () => {
    expect(whoAtTimeOut(left, NONE, team({}))?.playerId).toBe("2");
    expect(whoAtTimeOut(left, NONE, team({ positionCounts: {} }))?.playerId).toBe("1");
  });

  it("fills the lineup once every pick left is needed for it", () => {
    const short = team({ openSlots: { K: 1 }, openStarters: 1, rosterSpotsLeft: 1 });
    expect(whoAtTimeOut(left, NONE, short)?.playerId).toBe("4");
  });

  it("is anyone rather than nobody", () => {
    const full = team({ openSlots: { DEF: 1 }, openStarters: 1, rosterSpotsLeft: 1 });
    expect(whoAtTimeOut(left, NONE, full)?.playerId).toBe("1");
    expect(whoAtTimeOut(left, NONE, null)?.playerId).toBe("1");
    expect(whoAtTimeOut([], NONE, null)).toBeNull();
  });
});

const recent = (pickNo: number, name = `R${pickNo}`) => ({
  isYou: pickNo === 2 || pickNo === 7,
  kept: false,
  name,
  nflTeam: "SF",
  pickNo,
  playerId: String(pickNo),
  position: pickNo % 2 === 0 ? "WR" : "RB",
  price: null,
  round: Math.ceil(pickNo / 4),
  team: `T${pickNo}`,
});
const draft = {
  draftId: "d1",
  slot: 2,
  managerId: "m2",
  teams: 4,
  totalPicks: 16,
  picksMade: 6,
  complete: false,
  yourTurn: true,
  clock: { pickNo: 7, round: 2, roundPick: 3, slot: 2, managerId: "m2" },
  clockTeam: null,
  recent: [1, 2, 3, 4, 5, 6].map((n) => recent(n)),
  mine: [recent(2)],
  leaguemates: [1, 2, 3, 4].map((slot) => ({ slot, name: `Team ${slot}` })),
} as unknown as PracticeState;

describe("the draft as shown", () => {
  it("is the same everywhere: the picks, the count of them, the team picking", () => {
    const view = asShown(draft, null, 3);
    expect(view.draft).toMatchObject({ picksMade: 3, yourTurn: false, clockTeam: "T4" });
    expect(view.draft.clock).toMatchObject({ pickNo: 4, round: 1, roundPick: 4 });
    expect(view.draft.recent.map((p) => p.pickNo)).toEqual([1, 2, 3]);
    expect(view.coming.map((p) => p.pickNo)).toEqual([4, 5, 6]);
    expect([view.next.at, view.toYou]).toEqual(["1.04", true]);
  });

  it("is not over until the last pick is shown", () => {
    const over = { ...draft, complete: true, yourTurn: false, clock: null, picksMade: 16 };
    expect(boardNow(over, null).real).toBe(16);
    const view = asShown(over, null, 6);
    expect([view.draft.complete, view.toYou]).toEqual([false, false]);
    // Nobody has told the page of pick 7 yet: a snake's order says whose it is.
    expect(view.next.team).toBe("Team 2");
  });

  it("puts players back in the list whose pick is still to come", () => {
    const left = [player("20", "RB", 5), player("21", "WR", 9)];
    const { coming } = asShown(draft, null, 3);
    const known = new Map([["6", player("6", "WR", 7)]]);
    const ask = (query: string, position: string | null) =>
      withComing(left, coming, known, { query, position }).map((p) => p.playerId);
    expect(ask("", null)).toEqual(["4", "20", "5", "6", "21"]);
    expect(ask("r5", null)).toEqual(["20", "5", "21"]);
    expect(ask("", "WR")).toEqual(["4", "20", "6", "21"]);
  });
});
