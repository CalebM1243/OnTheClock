/** A Sleeper team over its league's limit (issue #1634). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type {
  LineupOut,
  OverRosterOut,
  WaiverAdvice,
  WaiverMove,
  WaiverPlayer,
  WaiverStream,
} from "../src/core/api.gen";
import { inOrder, type LeagueWeek, type MyLeague } from "../src/league/all-leagues";
import { afterDrops, ONE_MORE_SPOT } from "../src/league/after-drops";
import { pickupMove, streamMove } from "../src/league/move-row";
import { OverRosterCard } from "../src/league/OverRosterCard";
import { irJobs, nothingToDo, overFrom, workOut } from "../src/league/this-week";

afterEach(cleanup);

const GRAY = { playerId: "1", name: "Noah Gray", position: "TE", team: "KC" };
const HURST = { playerId: "2", name: "Ted Hurst", position: "WR", team: "TB" };
const over = (more: Partial<OverRosterOut> = {}): OverRosterOut => ({
  count: 1,
  drop: [GRAY],
  ir: [],
  taxi: [],
  pickupsOnly: false,
  ...more,
});

const GO = { platform: "sleeper", leagueId: "1180208371531350016" } as const;

describe("the card", () => {
  it("says how many, what it locks, whom to drop and who may move instead", () => {
    render(<OverRosterCard over={over({ taxi: [HURST] })} go={GO} />);
    expect(screen.getByRole("heading").textContent).toBe("You have 1 player too many.");
    screen.getByText("Sleeper locks your lineup and pickups until you drop one.");
    const names = [...document.querySelectorAll(".otl-over-row strong")].map((n) => n.textContent);
    expect(names).toEqual(["Drop Noah Gray", "Or move Ted Hurst to your taxi squad"]);
    expect(screen.getByRole("link", { name: "Open Sleeper" }).getAttribute("href")).toContain(
      GO.leagueId,
    );
  });

  it("speaks only of pickups where the lineup sets itself", () => {
    render(<OverRosterCard over={over({ count: 3, drop: [], pickupsOnly: true })} go={GO} />);
    expect(screen.getByRole("heading").textContent).toBe("You have 3 players too many.");
    screen.getByText("Sleeper locks your pickups until you drop 3.");
  });

  it("is not there within the limit", () => {
    const { container } = render(<OverRosterCard over={undefined} go={GO} />);
    expect(container.textContent).toBe("");
  });
});

it("takes the answer that names someone", () => {
  const unnamed = over({ drop: [] });
  expect(overFrom({ overRoster: unnamed }, { overRoster: over() })?.drop).toEqual([GRAY]);
  expect(overFrom({ overRoster: unnamed }, null)).toBe(unnamed);
  expect(overFrom({}, null)).toBeNull();
});

const mine = (more: Partial<LineupOut>): LineupOut =>
  ({ week: 16, holes: [], changes: [], best: [{}], startersKnown: true, ...more }) as LineupOut;
const theirs = {
  week: 16,
  moves: [],
  streams: [],
  trending: [],
  roster: [],
  alerts: [],
  lockHold: "",
  guillotine: null,
} as unknown as WaiverAdvice;

it("is never all set while over the limit", () => {
  expect(nothingToDo(mine({}), theirs, 0)).toBe(true);
  expect(nothingToDo(mine({ overRoster: over() }), theirs, 0)).toBe(false);
});

it("stands first among the person's leagues", () => {
  const league = (leagueId: string): MyLeague => ({
    platform: "sleeper",
    leagueId,
    name: leagueId,
    teams: 12,
    username: "me",
    undrafted: false,
    draftAt: null,
    over: false,
    readAt: null,
  });
  const locked: LeagueWeek = {
    kind: "ok",
    missing: null,
    work: workOut(
      { kind: "ok", lineup: mine({ overRoster: over() }) },
      { kind: "problem", message: "no" },
    ),
  };
  const quiet: LeagueWeek = { kind: "quiet", message: "" };
  const order = inOrder([league("a"), league("b")], (l) => (l.leagueId === "b" ? locked : quiet));
  expect(order.map((l) => l.leagueId)).toEqual(["b", "a"]);
});

it("does not lift a league whose lineup sets itself above one about to lock", () => {
  const league = (leagueId: string): MyLeague =>
    ({ platform: "sleeper", leagueId, undrafted: false, over: false }) as unknown as MyLeague;
  const work = (more: Partial<LineupOut>): LeagueWeek => ({
    kind: "ok",
    missing: null,
    work: workOut({ kind: "ok", lineup: mine(more) }, { kind: "problem", message: "no" }),
  });
  const weeks: Record<string, LeagueWeek> = {
    ball: work({ overRoster: over({ pickupsOnly: true }) }),
    locks: work({ overRoster: over() }),
    set: work({}),
  };
  const order = inOrder(["set", "ball", "locks"].map(league), (l) => weeks[l.leagueId] ?? null);
  expect(order.map((l) => l.leagueId)).toEqual(["locks", "ball", "set"]);
});

describe("what comes after the drop", () => {
  const man = (playerId: string, name: string): WaiverPlayer =>
    ({
      playerId,
      name,
      position: "RB",
      team: "KC",
      perGame: 5,
      thisWeek: 5,
      injury: null,
    }) as unknown as WaiverPlayer;
  const move = (drop: WaiverPlayer | null, toIr: WaiverPlayer | null = null): WaiverMove =>
    ({
      add: man("50", "New Man"),
      drop,
      toIr,
      gain: 9,
      bid: null,
      addable: "now",
    }) as unknown as WaiverMove;
  const gray = man("1", "Noah Gray");
  const other = man("7", "Other Man");
  const advice = (more: object): WaiverAdvice => ({ ...theirs, ...more });
  const second = (
    one: WaiverMove,
    card: OverRosterOut | undefined = over(),
  ): string | undefined => {
    const after = afterDrops(advice({ moves: [one] }), card);
    const [first] = after.moves;
    return first && pickupMove(first, after, 0).second?.text;
  };

  it("never drops or moves a player the card has already used", () => {
    expect(second(move(gray))).toBe(ONE_MORE_SPOT);
    expect(second(move(null, gray), over({ drop: [], ir: [GRAY] }))).toBe(ONE_MORE_SPOT);
    expect(second(move(other))).toBe("Drop Other Man");
  });

  it("says the same of a defense and of a player coming off injured reserve", () => {
    const stream = {
      add: man("51", "Bears"),
      current: null,
      drop: gray,
      needsDrop: false,
      addPoints: 8,
      currentPoints: 0,
      bid: null,
      addable: "now",
    } as unknown as WaiverStream;
    const back = { player: other, drop: gray, toIr: null, noRoom: false };
    const after = afterDrops(advice({ streams: [stream], irReturns: [back] }), over());
    const [defense] = after.streams;
    const row = defense && streamMove(defense);
    expect(row?.second).toBeNull();
    expect(row?.tags.map((t) => t.short)).toContain("Roster full");
    expect(irJobs(after)[0]?.second?.text).toBe(ONE_MORE_SPOT);
  });

  it("changes nothing within the limit", () => {
    const same = advice({ moves: [move(gray)] });
    expect(afterDrops(same, undefined)).toBe(same);
  });
});

it("knows on This week that the team is over when only the lineup says so", () => {
  const work = workOut({ kind: "ok", lineup: mine({ overRoster: over() }) }, {
    kind: "ok",
    advice: { ...theirs, irReturns: undefined } as unknown as WaiverAdvice,
    source: "sleeper",
  } as never);
  expect(work.theirs?.overRoster?.count).toBe(1);
});
