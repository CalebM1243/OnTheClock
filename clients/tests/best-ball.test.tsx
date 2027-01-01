/** A best ball league has no lineup to set: the League page doesn't ask for one (#1568). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut, ManagerProfileOut } from "../src/core/api.gen";
import { KIND_KEY, knownPlay, rememberKind, rememberPlay } from "../src/league/kind";
import { COUNTS_ITSELF } from "../src/league/best-ball";
import { LineupView } from "../src/league/Lineup";
import { playIn } from "../src/league/play";
import { Profiles } from "../src/league/Profiles";
import { Starters, startersLine } from "../src/league/Starters";
import { moreGroups } from "../src/league/tabs";

afterEach(cleanup);

const LEAGUE = "1180208371531350016";

function store(items: Record<string, string> = {}) {
  const map = new Map(Object.entries(items));
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => void map.set(key, value),
    removeItem: (key: string) => void map.delete(key),
  };
}

const chosen = () =>
  store({ "ontheclock.league.v1": JSON.stringify({ leagueId: LEAGUE, username: "bea" }) });
const text = (): string => document.body.textContent ?? "";

describe("how a league is played", () => {
  it("is read from the format answer", () => {
    expect(playIn({ guillotine: false })).toBe("usual");
    expect(playIn({ guillotine: true, bestBall: true })).toBe("guillotine");
    expect(playIn({ guillotine: false, bestBall: true })).toBe("best");
    expect(playIn({ bestBall: true, nothingToDecide: true })).toBe("settled");
    expect(playIn({ bestBall: "yes", nothingToDecide: true })).toBe("usual");
    expect(playIn(null)).toBe("usual");
  });

  it("is kept on the device, beside what older versions kept", () => {
    const kept = chosen();
    const of = { storage: kept, platform: "sleeper" as const };
    expect(knownPlay(of)).toBeNull();
    kept.setItem(KIND_KEY, JSON.stringify({ [`sleeper:${LEAGUE}`]: true, "espn:1": false }));
    expect(knownPlay(of)).toBe("guillotine");
    rememberPlay(kept, `sleeper:${LEAGUE}`, "best");
    expect(knownPlay(of)).toBe("best");
    expect(JSON.parse(kept.getItem(KIND_KEY) ?? "")).toMatchObject({ "espn:1": false });
  });

  it("stays best ball when an answer says only that it is no guillotine league", () => {
    const kept = chosen();
    const of = { storage: kept, platform: "sleeper" as const };
    rememberPlay(kept, `sleeper:${LEAGUE}`, "settled");
    rememberKind(kept, "sleeper", false);
    expect(knownPlay(of)).toBe("settled");
    rememberKind(kept, "sleeper", true);
    expect(knownPlay(of)).toBe("guillotine");
    rememberKind(kept, "sleeper", false);
    expect(knownPlay(of)).toBe("usual");
  });
});

describe("the More list", () => {
  const pages = (...asked: Parameters<typeof moreGroups>): string[] =>
    moreGroups(...asked).flatMap((group) => group.items.map((item) => item.tab.id));

  it("leaves Lineup regret out in best ball, and until the kind is known", () => {
    for (const play of ["best", "settled", null] as const) {
      expect(pages(play)).not.toContain("regret");
    }
    expect(pages("usual")).toContain("regret");
    expect(pages("guillotine")).toContain("regret");
    const without = pages("usual").filter((page) => page !== "regret");
    expect(pages("best")).toEqual(without);
    const about = moreGroups("best").flatMap((group) => group.items.map((item) => item.about));
    expect(about.join(" ")).not.toMatch(/lineup/i);
  });
});

const LINEUP = {
  week: 9,
  team: "Set And Forget",
  opponent: "Rams",
  noOdds: null,
  notes: [COUNTS_ITSELF, "Another note."],
  startersKnown: true,
  bestBall: true,
  fine: false,
  oddsSet: 0.6,
  oddsBest: 0.6,
  oddsIfTheyFix: null,
  pointsSet: 90,
  pointsBest: 90,
  weeklySource: "sleeper",
  opponentPoints: 80,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [{ slot: "RB", player: null }],
  projectionsAt: null,
  rainPending: false,
} as unknown as LineupOut;

describe("the Lineup tab", () => {
  const show = (lineup: LineupOut): void =>
    void render(
      <LineupView
        lineup={lineup}
        platform="sleeper"
        leagueId={LEAGUE}
        now={0}
        onRefresh={() => undefined}
      />,
    );

  it("says once that there is nothing to set, where the green tick stands elsewhere", () => {
    show(LINEUP);
    expect(screen.getAllByText(COUNTS_ITSELF)).toHaveLength(1);
    expect(screen.getByText("Another note.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "What counts this week" })).toBeTruthy();
    expect(text()).not.toMatch(/set lineup already|Best lineup|riskier pick/);
    expect(document.querySelector(".otl-fine-mark")).toBeNull();
  });

  it("stays as it was in any other league", () => {
    show({ ...LINEUP, bestBall: false, notes: [] });
    expect(text()).toContain("Your set lineup already has the most projected points.");
    expect(screen.getByRole("heading", { name: "Best lineup" })).toBeTruthy();
    expect(text()).not.toContain("Best ball");
  });
});

describe("This week", () => {
  it("shows who counts, and calls no lineup set", () => {
    const line = (lineup: LineupOut): string => startersLine(lineup, true);
    const seat = { playerId: "1", name: "One", kickoff: "2026-12-27T18:00:00Z" };
    const lineup = { ...LINEUP, best: [{ slot: "RB", player: seat }] } as unknown as LineupOut;
    expect(line({ ...lineup, bestBall: false })).toBe("All set: 90.0 points");
    expect(line(lineup)).toBe("Best lineup 90.0");
    render(<Starters lineup={lineup} kept={false} onOpen={() => undefined} />);
    expect(screen.getByRole("heading", { name: "What counts this week" })).toBeTruthy();
  });
});

describe("Managers", () => {
  const manager = (team: number): ManagerProfileOut => ({
    team,
    badges: [],
    benchPoints: 12,
    dropRegret: null,
    hitRate: 0.5,
    lineupEfficiency: 1,
    pickupHits: team,
    pickups: 4,
    tradeNet: 0,
    trades: team,
    weeks: 3,
  });

  it("says nothing of lineups in best ball, and starts from the pickups", () => {
    const show = (bestBall: boolean): void => {
      cleanup();
      render(
        <Profiles
          profiles={[manager(1), manager(2)]}
          label={(team) => `Team ${team}`}
          bestBall={bestBall}
        />,
      );
    };
    show(false);
    expect(text()).toContain("Best lineup");
    show(true);
    expect(text()).toContain("Pickups");
    expect(text()).not.toMatch(/Best lineup|benched/i);
  });
});
