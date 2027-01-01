/**
 * "Done" on a job we can't see being done (issue #1714), and two defenses for one spot
 * (issue #1717): where the button is, what counts after it, when a mark ends by itself, and
 * the words that replace "Nothing to do".
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type {
  LineupOut,
  LineupPlayerOut,
  WaiverAdvice,
  WaiverMove,
  WaiverPlayer,
  WaiverStream,
} from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { allMarked, allSet } from "../src/league/all-leagues";
import { LineupView } from "../src/league/Lineup";
import { MarkedLeague, OneDefense } from "../src/league/marked";
import {
  addMark,
  DONE_KEY,
  dropMark,
  forgetHeld,
  marksOf,
  type Whose,
} from "../src/league/marked-done";
import type { Platform } from "../src/league/load";
import { oneDefense, withoutDone, workOut } from "../src/league/this-week";
import { ThisWeekView } from "../src/league/ThisWeek";
import { AdviceView } from "../src/league/Waivers";
import { clearSavedLeague } from "../src/site/saved-league";

const TOKEN = "league-token-0123456789";
const NOW = Date.parse("2026-12-22T01:00:00Z");
const TONIGHT = "2026-12-22T08:00:00Z";
const SUNDAY = "2026-12-27T18:00:00Z";
const READ = "2026-12-21T20:00:00Z";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem = (key: string): string | null => this.data.get(key) ?? null;
  setItem = (key: string, value: string): void => void this.data.set(key, value);
  removeItem = (key: string): void => void this.data.delete(key);
}

const blocked: TextStore = {
  getItem: () => {
    throw new Error("blocked");
  },
  setItem: () => {
    throw new Error("blocked");
  },
};

beforeEach(forgetHeld);
afterEach(cleanup);

const lp = (name: string): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "RB",
  team: "KC",
  injury: null,
  projected: 10,
  low: 3,
  high: 18,
  locked: false,
  rain: false,
  counted: null,
  kickoff: SUNDAY,
});

const lineup = (more: Partial<LineupOut> = {}): LineupOut => ({
  week: 16,
  team: "Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.5,
  oddsBest: 0.6,
  oddsIfTheyFix: null,
  pointsSet: 90,
  pointsBest: 100,
  weeklySource: "sleeper",
  opponentPoints: 99,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [{ slot: "DEF", player: lp("Anyone") }],
  projectionsAt: READ,
  rainPending: false,
  ...more,
});

const change = { start: lp("Ann"), sit: lp("Bob"), pointsChange: 3, oddsChange: null, moves: [] };

const wp = (name: string, position = "WR"): WaiverPlayer => ({
  playerId: name,
  name,
  position,
  team: "BUF",
  injury: null,
  perGame: 10,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  counted: null,
  projected: 11,
});

const move = (name: string, more: Partial<WaiverMove> = {}): WaiverMove => ({
  add: wp(name),
  drop: wp(`${name} out`),
  after: [],
  dropStarts: false,
  bid: null,
  overLimit: null,
  weeksLeft: null,
  gain: 9,
  toIr: null,
  fromNextWeek: false,
  addable: "now",
  ...more,
});

const claim = (name: string): WaiverMove => move(name, { addable: "claim" });

const steelers = (): WaiverMove => ({
  ...claim("Pittsburgh Steelers"),
  add: wp("Pittsburgh Steelers", "DEF"),
});

const patriots: WaiverStream = {
  add: wp("New England Patriots", "DEF"),
  addPoints: 9,
  addable: "now",
  bid: null,
  current: wp("Tampa Bay Buccaneers", "DEF"),
  currentPoints: 4,
  drop: wp("Tampa Bay Buccaneers", "DEF"),
  needsDrop: false,
};

const advice = (more: Partial<WaiverAdvice> = {}): WaiverAdvice => ({
  season: 2026,
  week: 16,
  played: [],
  lookAgain: null,
  guillotine: null,
  budgetLeft: null,
  projectionsAt: READ,
  starters: [],
  roster: [],
  moves: [],
  streams: [],
  linesAt: null,
  injuriesAt: null,
  hasDefenders: false,
  weeklySource: "sleeper",
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  keepsPlayers: false,
  trendingAt: null,
  newsWindow: null,
  refreshSeconds: null,
  alerts: [],
  irReturns: [],
  resting: [],
  trending: [],
  ...more,
});

const whose = (storage: TextStore, platform: Platform = "sleeper"): Whose => ({
  storage,
  who: "me",
  platform,
  leagueId: "1",
});
const shown = (more: { week?: number; read?: string | null; now?: number } = {}) => ({
  week: 16,
  read: null,
  now: NOW,
  ...more,
});
const keys = (set: ReadonlySet<string>) => [...set];

describe("a mark", () => {
  it("is kept per account, league and week, and can be undone", () => {
    const store = new Store();
    addMark(whose(store), shown(), "a", null);
    expect(keys(marksOf(whose(store), shown()))).toEqual(["a"]);
    expect(keys(marksOf({ ...whose(store), who: "other" }, shown()))).toEqual([]);
    expect(keys(marksOf({ ...whose(store), leagueId: "2" }, shown()))).toEqual([]);
    expect(keys(marksOf(whose(store), shown({ week: 17 })))).toEqual([]);
    dropMark(whose(store), "a");
    expect(keys(marksOf(whose(store), shown()))).toEqual([]);
  });

  it("of a Sleeper claim ends once the claim has run", () => {
    const store = new Store();
    addMark(whose(store), shown(), "a", Date.parse(TONIGHT));
    expect(marksOf(whose(store), shown()).size).toBe(1);
    expect(marksOf(whose(store), shown({ now: Date.parse(TONIGHT) })).size).toBe(0);
  });

  it("on ESPN ends once the league has been read again", () => {
    const store = new Store();
    const espn = whose(store, "espn");
    addMark(espn, shown({ read: READ }), "a", null);
    expect(marksOf(espn, shown({ read: READ })).size).toBe(1);
    expect(marksOf(espn, shown({ read: "2026-12-22T00:30:00Z" })).size).toBe(0);
  });

  it("stays until the page closes where storage is blocked", () => {
    addMark(whose(blocked), shown(), "a", null);
    expect(marksOf(whose(blocked), shown()).size).toBe(1);
    forgetHeld();
    expect(marksOf(whose(blocked), shown()).size).toBe(0);
  });

  it("goes on signing out, and damaged storage is empty", () => {
    const store = new Store();
    addMark(whose(store), shown(), "a", null);
    clearSavedLeague(store);
    expect(store.getItem(DONE_KEY)).toBeNull();
    store.setItem(DONE_KEY, "{");
    expect(marksOf(whose(store), shown()).size).toBe(0);
  });
});

const work = (mine: LineupOut, theirs: WaiverAdvice) =>
  workOut({ kind: "ok", lineup: mine }, { kind: "ok", advice: theirs });

describe("the work without what is marked done", () => {
  it("leaves it out of the counts and never says all set", () => {
    const all = work(lineup({ changes: [change] }), advice({ moves: [move("Cal")] }));
    expect([all.todo, all.changes, all.count]).toEqual([2, 1, 2]);
    const one = withoutDone(all, (job) => job.first.text === "Start Ann");
    expect([one.todo, one.changes, one.count, one.done.length]).toEqual([1, 0, 1, 1]);
    const none = withoutDone(all, () => true);
    expect([none.todo, none.count, allSet(none), allMarked(none)]).toEqual([0, 0, false, true]);
  });
});

/** This week as the page draws it, in a league of one site. */
function week(
  platform: Platform,
  mine: LineupOut,
  theirs: WaiverAdvice,
  store = new Store(),
  now = NOW,
) {
  render(
    <MarkedLeague
      storage={store}
      token={TOKEN}
      platform={platform}
      leagueId="1"
      lineup={mine}
      advice={theirs}
      now={now}
    >
      <ThisWeekView
        lineup={{ kind: "ok", lineup: mine }}
        advice={{ kind: "ok", advice: theirs }}
        platform={platform}
        leagueId="1"
        onOpen={() => undefined}
        onAgain={() => undefined}
        now={now}
      />
    </MarkedLeague>,
  );
  return store;
}

const done = (what: string) => screen.queryByRole("button", { name: `Done: ${what}` });
const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ");

describe("Done on This week", () => {
  it("is on a Sleeper claim, not on a Sleeper lineup change or free add", () => {
    week("sleeper", lineup({ changes: [change] }), advice({ moves: [claim("Wan"), move("Cal")] }));
    expect(done("Claim Wan")).not.toBeNull();
    expect(done("Start Ann")).toBeNull();
    expect(done("Add Cal")).toBeNull();
  });

  it("folds the row into a line with Undo, counts again after it, and survives a reload", () => {
    const mine = lineup({ changes: [change] });
    const theirs = advice({ moves: [move("Cal")] });
    const store = week("espn", mine, theirs);
    expect(text()).toContain("2 changes to make");
    fireEvent.click(done("Start Ann") as HTMLElement);
    expect(text()).toContain("Start Ann Marked done");
    expect(text()).not.toContain("2 changes to make");
    expect(text()).toContain("Marking a move as done doesn't stop its reminder.");
    cleanup();
    week("espn", mine, theirs, store);
    expect(done("Start Ann")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Undo: Start Ann" }));
    expect(text()).toContain("2 changes to make");
  });

  it("says nothing is left, not that there is nothing to do", () => {
    week("espn", lineup({ changes: [change] }), advice({ moves: [move("Cal")] }));
    fireEvent.click(done("Start Ann") as HTMLElement);
    fireEvent.click(done("Add Cal") as HTMLElement);
    expect(text()).toContain("Nothing left to do. 2 marked done.");
    expect(text()).not.toContain("Nothing to do right now.");
  });

  it("is back after a new read of ESPN", () => {
    const store = week("espn", lineup({ changes: [change] }), advice());
    fireEvent.click(done("Start Ann") as HTMLElement);
    cleanup();
    const later = { projectionsAt: "2026-12-22T00:30:00Z" };
    week("espn", lineup({ changes: [change], ...later }), advice(later), store);
    expect(done("Start Ann")).not.toBeNull();
  });
});

describe("Done on Lineup and Waivers", () => {
  it("is on an ESPN change on Lineup, which then says nothing is left", () => {
    render(
      <MarkedLeague
        storage={new Store()}
        token={TOKEN}
        platform="espn"
        leagueId="1"
        lineup={lineup({ changes: [change] })}
        now={NOW}
      >
        <LineupView
          lineup={lineup({ changes: [change] })}
          platform="espn"
          now={NOW}
          onRefresh={() => undefined}
        />
      </MarkedLeague>,
    );
    fireEvent.click(done("Start Ann") as HTMLElement);
    expect(text()).toContain("Nothing left to do. 1 marked done.");
    expect(text()).not.toContain("Nothing to change");
    expect(done("Start Ann")).toBeNull();
  });

  it("of a claim on This week ends when that claim has run", () => {
    const theirs = advice({ moves: [{ ...claim("Wan"), claimRuns: TONIGHT }] });
    const mine = lineup();
    const store = week("sleeper", mine, theirs);
    fireEvent.click(done("Claim Wan") as HTMLElement);
    expect(done("Claim Wan")).toBeNull();
    cleanup();
    week("sleeper", mine, theirs, store, Date.parse(TONIGHT));
    expect(done("Claim Wan")).not.toBeNull();
  });

  it("still takes on an old answer whose run time has passed", () => {
    const theirs = advice({ moves: [{ ...claim("Wan"), claimRuns: READ }] });
    week("sleeper", lineup(), theirs);
    fireEvent.click(done("Claim Wan") as HTMLElement);
    expect(done("Claim Wan")).toBeNull();
  });

  it("makes a claim due when it runs", () => {
    const theirs = advice({ moves: [{ ...claim("Wan"), claimRuns: TONIGHT }] });
    expect(work(lineup(), theirs).picked?.pickups[0]?.due).toBe(Date.parse(TONIGHT));
  });

  it("folds a claim on Waivers", () => {
    const theirs = advice({ moves: [claim("Wan")] });
    render(
      <MarkedLeague
        storage={new Store()}
        token={TOKEN}
        platform="sleeper"
        leagueId="1"
        advice={theirs}
        now={NOW}
      >
        <AdviceView advice={theirs} now={NOW} onRefresh={() => undefined} />
      </MarkedLeague>,
    );
    fireEvent.click(done("Claim Wan") as HTMLElement);
    expect(text()).toContain("Claim Wan Marked done");
    expect(text()).toContain("Nothing left to do. 1 marked done.");
  });
});

const NOTE = "You need only one of these two defenses.";
const both = () => advice({ moves: [steelers()], streams: [patriots], linesAt: READ });
const sleeperWork = (mine: LineupOut, theirs: WaiverAdvice) =>
  oneDefense(workOut({ kind: "ok", lineup: mine }, { kind: "ok", advice: theirs }));

describe("after a tap", () => {
  it("puts the focus on the job's Undo, and after Undo on its Done", async () => {
    week("sleeper", lineup(), advice({ moves: [claim("Wan")] }));
    fireEvent.click(done("Claim Wan") as HTMLElement);
    const undo = screen.getByRole("button", { name: "Undo: Claim Wan" });
    await waitFor(() => expect(document.activeElement).toBe(undo));
    fireEvent.click(undo);
    await waitFor(() => expect(document.activeElement).toBe(done("Claim Wan")));
  });
});

describe("what a marked job shows", () => {
  it("keeps his picture, and arrives softly only right after the tap", () => {
    const theirs = advice({ moves: [claim("Wan")] });
    const store = week("sleeper", lineup(), theirs);
    fireEvent.click(done("Claim Wan") as HTMLElement);
    const line = () => document.querySelector(".otl-marked li") as HTMLElement;
    expect(line().querySelector(".op-lead")).not.toBeNull();
    expect(line().dataset["fresh"]).toBe("true");
    cleanup();
    week("sleeper", lineup(), theirs, store);
    expect(line().dataset["fresh"]).toBe("false");
  });

  it("says all is done in large words", () => {
    week("sleeper", lineup(), advice({ moves: [claim("Wan")] }));
    fireEvent.click(done("Claim Wan") as HTMLElement);
    expect(document.querySelector(".otl-alldone strong")?.textContent).toBe("Nothing left to do.");
  });

  it("leaves a quiet way to the league on Waivers once all is marked", () => {
    const theirs = advice({ moves: [claim("Wan")] });
    render(
      <MarkedLeague
        storage={new Store()}
        token={TOKEN}
        platform="sleeper"
        leagueId="1"
        advice={theirs}
        now={NOW}
      >
        <AdviceView
          advice={theirs}
          now={NOW}
          onRefresh={() => undefined}
          go={{ platform: "sleeper", leagueId: "1048392847562039296" }}
        />
      </MarkedLeague>,
    );
    const link = () => screen.getByRole("link", { name: "Open Sleeper" }).dataset["kind"];
    expect(link()).toBe("primary");
    fireEvent.click(done("Claim Wan") as HTMLElement);
    expect(link()).toBeUndefined();
  });
});

describe("two defenses for one spot", () => {
  it("notes the second and counts the two as one change", () => {
    const got = sleeperWork(lineup(), both());
    expect(got.twin).toBe(true);
    expect(got.todo).toBe(1);
    expect(got.picked?.pickups.map((job) => job.notes.includes(NOTE))).toEqual([false, true]);
    expect(got.picked?.pickups.map((job) => job.instead === true)).toEqual([false, true]);
  });

  it("says as many changes as there are rows, the second defense indented under its own", () => {
    week("espn", lineup(), advice({ ...both(), moves: [claim("Wan"), steelers()] }));
    const rows = [...document.querySelectorAll<HTMLElement>(".otl-jobs > li")];
    const own = rows.filter((row) => row.dataset["instead"] === undefined);
    expect([rows.length, own.length]).toEqual([3, 2]);
    expect(document.querySelector(".otl-go-count")?.textContent).toBe("2 changes to make");
  });

  it("stays as it is with two spots, one row, or one defense named twice", () => {
    const two = lineup({
      best: [
        { slot: "DEF", player: lp("A") },
        { slot: "DEF", player: lp("B") },
      ],
    });
    expect(sleeperWork(two, both()).twin).toBe(false);
    expect(sleeperWork(lineup(), advice({ moves: [steelers()] })).twin).toBe(false);
    const same = { ...patriots, add: wp("Pittsburgh Steelers", "DEF") };
    const theirs = advice({ moves: [steelers()], streams: [same], linesAt: READ });
    expect(sleeperWork(lineup(), theirs).twin).toBe(false);
  });

  it.each([0, 1])("with one marked done, keeps the note on the other (%i)", (which) => {
    const all = workOut({ kind: "ok", lineup: lineup() }, { kind: "ok", advice: both() });
    const rows = all.picked?.pickups ?? [];
    const got = oneDefense(withoutDone(all, (job) => job.key === rows[which]?.key));
    expect(got.picked?.pickups.map((job) => job.notes.includes(NOTE))).toEqual([true]);
    expect([got.todo, got.count, got.twin]).toEqual([0, 0, true]);
    const none = oneDefense(withoutDone(all, () => true));
    expect([none.todo, none.count, none.twin]).toEqual([0, 0, false]);
  });

  it("says on Waivers which one it stands instead of", () => {
    const view = (one: boolean) =>
      render(
        <OneDefense.Provider value={one}>
          <AdviceView advice={both()} now={NOW} onRefresh={() => undefined} />
        </OneDefense.Provider>,
      );
    view(true);
    expect(document.body.textContent).toContain(
      "Instead of the Steelers claim above, if you'd rather have one now. You need only one.",
    );
    cleanup();
    view(false);
    expect(document.body.textContent).not.toContain("Instead of the");
  });
});
