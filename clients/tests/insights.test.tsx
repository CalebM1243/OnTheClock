import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { Face, Faces } from "../src/league/faces";
import { PicturesFrom } from "../src/league/pics";
import { lastWeek, leaderboard, teamSeries, trailWeeks } from "../src/league/insights";

afterEach(cleanup);

type Side = TransactionCard["moves"][number]["sides"][number];

const side = (
  team: number,
  gain: number,
  firstWeek: number | null,
  trail: number[],
  weeks?: number[],
): Side => ({
  team,
  gets: ["P"],
  gives: [],
  gain,
  weeks: trail.length,
  firstWeek,
  getsPlayers: [],
  givesPlayers: [],
  trail,
  trailWeeks: weeks ?? trail.map((_, i) => (firstWeek ?? 1) + i),
});

const CARD: TransactionCard = {
  whatif: null,
  luck: null,
  regret: null,
  weeksGraded: 4,
  teamNames: {},
  profiles: [],
  readAt: null,
  teams: [
    { team: 1, trades: 10, waivers: 2, total: 12, moves: 2 },
    { team: 2, trades: -10, waivers: 0, total: -10, moves: 1 },
    { team: 3, trades: 0, waivers: 0, total: 0, moves: 0 },
  ],
  moves: [
    {
      kind: "trade",
      week: 2,
      winner: 1,
      swing: 20,
      sides: [side(1, 10, 2, [4, 10]), side(2, -10, 2, [-3, -10])],
    },
    { kind: "waiver", week: 3, winner: null, swing: 2, sides: [side(1, 2, 3, [2])] },
  ],
};

describe("team series", () => {
  it("builds each team's running total, holding the last value", () => {
    const rows = teamSeries(CARD);
    expect(rows.find((r) => r.team === 1)?.values).toEqual([0, 4, 12, 12]);
    expect(rows.find((r) => r.team === 2)?.values).toEqual([0, -3, -10, -10]);
    expect(rows.find((r) => r.team === 3)?.values).toEqual([0, 0, 0, 0]);
  });

  it("places each point on its own week when the trail skips one", () => {
    const gap: TransactionCard = {
      ...CARD,
      whatif: null,
      luck: null,
      regret: null,
      weeksGraded: 3,
      moves: [
        { kind: "waiver", week: 1, winner: null, swing: 9, sides: [side(1, 9, 1, [5, 9], [1, 4])] },
      ],
    };
    expect(lastWeek(gap)).toBe(4);
    expect(teamSeries(gap).find((r) => r.team === 1)?.values).toEqual([5, 5, 5, 9]);
  });

  it("copes with a card from an older server (no trail, no weeks)", () => {
    const old = JSON.parse(JSON.stringify(CARD)) as TransactionCard;
    for (const m of old.moves)
      for (const s of m.sides) {
        delete (s as { trail?: unknown }).trail;
        delete (s as { trailWeeks?: unknown }).trailWeeks;
      }
    expect(teamSeries(old).find((r) => r.team === 1)?.values).toEqual([0, 0, 0, 0]);
  });

  it("numbers an older server's trail from the first week", () => {
    const s = side(1, 3, 5, [1, 3]);
    delete (s as { trailWeeks?: unknown }).trailWeeks;
    expect(trailWeeks(s)).toEqual([5, 6]);
    expect(trailWeeks(side(1, 3, null, [1, 3], [9]))).toEqual([1, 2]); // lengths disagree
  });
});

describe("leaderboard", () => {
  it("names the best and worst trader, best pickup and biggest trade", () => {
    const board = leaderboard(CARD);
    expect(board.bestTrader).toEqual({ team: 1, points: 10 });
    expect(board.worstTrader).toEqual({ team: 2, points: -10 });
    expect(board.bestPickup?.side.gain).toBe(2);
    expect(board.biggestTrade?.swing).toBe(20);
  });

  it("shows no trader tiles when nobody gained or lost", () => {
    const flat: TransactionCard = {
      ...CARD,
      moves: CARD.moves.map((m) => ({ ...m, sides: m.sides.map((x) => ({ ...x, gain: 0 })) })),
    };
    const board = leaderboard(flat);
    expect(board.bestTrader).toBeNull();
    expect(board.worstTrader).toBeNull();
  });

  it("never names one team both best and worst, and skips teams with no moves", () => {
    const one = { ...CARD, teams: [{ team: 3, trades: -5, waivers: 0, total: -5, moves: 0 }] };
    expect(leaderboard(one).worstTrader).toBeNull();
    const single = { ...CARD, teams: [{ team: 1, trades: 5, waivers: 0, total: 5, moves: 1 }] };
    expect(leaderboard(single).bestTrader?.team).toBe(1);
    expect(leaderboard(single).worstTrader).toBeNull();
  });

  it("judges a trader on the trades without picks or money only", () => {
    const sold = { ...CARD.moves[0]!, sides: [side(1, 40, 3, [40]), side(2, -40, 3, [-40])] };
    const paid = { ...CARD.moves[0]!, sides: [side(2, 30, 3, [30]), side(1, -30, 3, [-30])] };
    const picks = { ...sold, picks: 2 };
    const money = { ...paid, money: true };
    const board = leaderboard({ ...CARD, moves: [...CARD.moves, picks, money] });
    expect(board.bestTrader).toEqual({ team: 1, points: 10 });
    expect(board.worstTrader).toEqual({ team: 2, points: -10 });
  });

  it("shows no trader tiles when every trade had picks", () => {
    const moves = CARD.moves.map((m) => (m.kind === "trade" ? { ...m, picks: 1 } : m));
    const board = leaderboard({ ...CARD, moves });
    expect(board.bestTrader).toBeNull();
    expect(board.worstTrader).toBeNull();
  });

  it("has no best pickup when every pickup lost points, and no trade when none", () => {
    const losing: TransactionCard = {
      ...CARD,
      moves: [
        { kind: "free_agent", week: 3, winner: null, swing: -2, sides: [side(1, -2, 3, [-2])] },
      ],
    };
    const board = leaderboard(losing);
    expect(board.bestPickup).toBeNull();
    expect(board.biggestTrade).toBeNull();
  });

  it("picks the biggest trade by size, a loss counting as much as a gain", () => {
    const moves = [
      { ...CARD.moves[0]!, swing: 5 },
      { ...CARD.moves[0]!, swing: -30 },
    ];
    expect(leaderboard({ ...CARD, moves }).biggestTrade?.swing).toBe(-30);
  });
});

describe("the faces beside a graded move", () => {
  const JJ = { playerId: "1", name: "Justin Jefferson", position: "WR", team: "MIN" };
  const shown = (ui: preact.ComponentChildren) =>
    render(<PicturesFrom platform="sleeper">{ui}</PicturesFrom>);

  it("shows letters for a player with no picture", () => {
    const { container } = shown(<Face name="Justin Jefferson" player={undefined} />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector(".op-letters")?.getAttribute("data-letters")).toBe("JJ");
  });

  it("shows his face from the league's site", () => {
    const { container } = shown(<Face name="Justin Jefferson" player={JJ} />);
    expect(container.querySelector(".op-head")?.getAttribute("src")).toContain("/thumb/1.jpg");
  });

  it("shows three pictures and a +N chip for the rest", () => {
    const names = ["A A", "B B", "C C", "D D", "E E"];
    const { container } = shown(<Faces names={names} players={undefined} />);
    const chips = container.querySelectorAll(".otl-avatar");
    expect(chips).toHaveLength(4);
    expect(chips[3]?.textContent).toBe("+2");
  });

  it("shows no chip for three or fewer, and nothing for none", () => {
    const three = shown(<Faces names={["A A", "B B", "C C"]} players={undefined} />);
    expect(three.container.textContent).not.toContain("+");
    cleanup();
    const none = shown(<Faces names={[]} players={undefined} />);
    expect(none.container.childNodes).toHaveLength(0);
  });
});

describe("best pickup ranking", () => {
  it("ranks by lineup gain above replacement, not raw points, losses last", () => {
    const pick = (gain: number, name: string) => ({
      kind: "waiver" as const,
      week: 3,
      winner: null,
      swing: gain,
      sides: [{ ...side(1, gain, 3, [gain]), gets: [name] }],
    });
    const card = { ...CARD, moves: [pick(-4, "Loser"), pick(15, "Starter"), pick(6, "Bench")] };
    expect(leaderboard(card).bestPickup?.side.gets).toEqual(["Starter"]);
  });
});
