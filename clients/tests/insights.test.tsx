import { cleanup, fireEvent, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { Avatar, Avatars } from "../src/league/Avatars";
import { initials, lastWeek, leaderboard, teamSeries, trailWeeks } from "../src/league/insights";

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
  getsPhotos: [],
  givesPhotos: [],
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
    const flat = { ...CARD, teams: CARD.teams.map((t) => ({ ...t, trades: 0 })) };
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

describe("initials", () => {
  it("takes the first and last name's letters", () => {
    expect(initials("Justin Jefferson")).toBe("JJ");
    expect(initials("Amon-Ra St. Brown")).toBe("AB");
    expect(initials("cal")).toBe("C");
    expect(initials("")).toBe("?");
    expect(initials("49ers D/ST")).toBe("ED"); // digits and marks are dropped
  });
});

describe("avatars", () => {
  it("shows letters when there is no picture", () => {
    const { container } = render(<Avatar name="Justin Jefferson" photo="" />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector(".op-letters")?.getAttribute("data-letters")).toBe("JJ");
    expect(container.querySelector("[aria-hidden='true']")).not.toBeNull();
  });

  it("loads a picture without a referrer, decoratively, and falls back on error", () => {
    const url = "https://sleepercdn.com/content/nfl/players/thumb/1.jpg";
    const { container } = render(<Avatar name="Justin Jefferson" photo={url} />);
    const img = container.querySelector("img") as HTMLImageElement;
    expect(img.getAttribute("src")).toBe(url);
    expect(img.getAttribute("referrerpolicy")).toBe("no-referrer");
    expect(img.getAttribute("alt")).toBe("");
    fireEvent.error(img);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector(".op-letters")?.getAttribute("data-letters")).toBe("JJ");
  });

  it("shows three pictures and a +N chip for the rest", () => {
    const names = ["A A", "B B", "C C", "D D", "E E"];
    const { container } = render(<Avatars names={names} photos={[]} />);
    const chips = container.querySelectorAll(".otl-avatar");
    expect(chips).toHaveLength(4);
    expect(chips[3]?.textContent).toBe("+2");
  });

  it("shows no chip for three or fewer, and nothing for none", () => {
    const three = render(<Avatars names={["A A", "B B", "C C"]} photos={[]} />);
    expect(three.container.textContent).not.toContain("+");
    cleanup();
    const none = render(<Avatars names={[]} photos={[]} />);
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
