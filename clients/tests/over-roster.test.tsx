/** A Sleeper team over its league's limit (issue #1634). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut, OverRosterOut, WaiverAdvice } from "../src/core/api.gen";
import { inOrder, type LeagueWeek, type MyLeague } from "../src/league/all-leagues";
import { OverRosterCard } from "../src/league/OverRosterCard";
import { nothingToDo, overFrom, workOut } from "../src/league/this-week";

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
const theirs = { week: 16, moves: [], lockHold: "", guillotine: null } as unknown as WaiverAdvice;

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
