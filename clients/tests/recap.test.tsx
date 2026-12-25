import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { Recap } from "../src/league/Recap";
import { leaderboard } from "../src/league/insights";
import { buildAwards, recapText } from "../src/league/recap-text";

afterEach(cleanup);

const CARD: TransactionCard = {
  whatif: null,
  luck: null,
  regret: null,
  weeksGraded: 9,
  readAt: null,
  teamNames: {},
  profiles: [],
  teams: [
    { team: 3, trades: 28, waivers: 4.5, total: 32.5, moves: 4 },
    { team: 5, trades: -18, waivers: 0, total: -18, moves: 1 },
  ],
  moves: [
    {
      kind: "trade",
      week: 4,
      winner: 3,
      swing: 46,
      sides: [
        {
          team: 3,
          gets: ["Star"],
          gives: ["A", "B"],
          gain: 28,
          weeks: 8,
          firstWeek: null,
          getsPlayers: [],
          givesPlayers: [],
          trail: [],
          trailWeeks: [],
        },
        {
          team: 5,
          gets: ["A", "B"],
          gives: ["Star"],
          gain: -18,
          weeks: 8,
          firstWeek: null,
          getsPlayers: [],
          givesPlayers: [],
          trail: [],
          trailWeeks: [],
        },
      ],
    },
    {
      kind: "waiver",
      week: 2,
      winner: null,
      swing: 12,
      sides: [
        {
          team: 3,
          gets: ["Wire"],
          gives: [],
          gain: 12,
          weeks: 9,
          firstWeek: null,
          getsPlayers: [],
          givesPlayers: [],
          trail: [],
          trailWeeks: [],
        },
      ],
    },
  ],
};

describe("buildAwards", () => {
  it("is empty with no data", () => {
    expect(buildAwards({})).toEqual([]);
  });

  it("names trade awards with team names", () => {
    const awards = buildAwards({ transactions: CARD, teamName: (t) => `Squad ${t}` });
    const ids = awards.map((a) => a.id);
    expect(ids).toEqual(["best-trade", "worst-trade", "best-pickup", "market", "busiest"]);
    expect(awards[0]?.winner).toBe("Squad 3");
    expect(awards[1]?.winner).toBe("Squad 5");
    expect(awards[1]?.stat).toBe("-18.0 pts");
  });

  it("says 1 win, not 1 wins", () => {
    const [luckiest] = buildAwards({ luck: [{ team: "A", wins: 1, expectedWins: 0.4 }] });
    expect(luckiest?.stat).toBe("1 win");
  });

  it("adds bench, luck and draft awards when given", () => {
    const awards = buildAwards({
      bench: [
        { team: "A", pointsLeft: 40, winsCost: 1 },
        { team: "B", pointsLeft: 90, winsCost: 3 },
      ],
      luck: [
        { team: "A", wins: 5, expectedWins: 7 },
        { team: "B", wins: 9, expectedWins: 6 },
      ],
      draft: [
        { team: "A", player: "Gem", round: 9, surplus: 80 },
        { team: "B", player: "Flop", round: 1, surplus: -60 },
      ],
    });
    const by = Object.fromEntries(awards.map((a) => [a.id, a]));
    expect(by.bench?.winner).toBe("B");
    expect(by.bench?.detail).toBe("Cost 3 wins.");
    expect(by.unluckiest?.winner).toBe("A");
    expect(by.luckiest?.winner).toBe("B");
    expect(by.luckiest?.stat).toBe("9 wins");
    expect(by.steal?.winner).toBe("A");
    expect(by.bust?.winner).toBe("B");
  });

  it("skips awards nobody earned", () => {
    const awards = buildAwards({
      luck: [{ team: "A", wins: 6, expectedWins: 6 }],
      draft: [{ team: "A", player: "P", round: 1, surplus: 0 }],
    });
    expect(awards).toEqual([]);
  });

  it("writes plain text", () => {
    const text = recapText(buildAwards({ transactions: CARD }));
    expect(text.startsWith("Season recap\n\nBest trade: Team 3 (+28.0 pts)")).toBe(true);
  });
});

describe("Recap", () => {
  it("shows an empty note", () => {
    render(<Recap input={{}} />);
    expect(screen.getByText(/No awards yet/)).toBeTruthy();
  });

  it("copies the recap text", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<Recap input={{ transactions: CARD }} />);
    fireEvent.click(screen.getByText("Copy as text"));
    await waitFor(() => expect(screen.getByText("Copied the recap.")).toBeTruthy());
    expect(writeText.mock.calls[0]?.[0]).toContain("Best trade");
  });
});

const side = (team: number, gain: number) => ({
  team,
  gets: ["X"],
  gives: ["Y"],
  gain,
  weeks: 5,
  firstWeek: null,
  getsPlayers: [],
  givesPlayers: [],
  trail: [],
  trailWeeks: [],
});
const trade = (week: number, winner: number | null, a: number, b: number) => ({
  kind: "trade" as const,
  week,
  winner,
  swing: Math.abs(a - b),
  sides: [side(1, a), side(2, b)],
});

describe("trade award picking", () => {
  it("picks the worst side across all trades, not the biggest swing's loser", () => {
    const card: TransactionCard = {
      whatif: null,
      luck: null,
      regret: null,
      weeksGraded: 5,
      readAt: null,
      teamNames: {},
      profiles: [],
      teams: [],
      moves: [trade(2, 1, 50, -5), trade(3, 2, 2, -30)],
    };
    const by = Object.fromEntries(buildAwards({ transactions: card }).map((a) => [a.id, a]));
    expect(by["best-trade"]?.stat).toBe("+50.0 pts");
    expect(by["worst-trade"]?.stat).toBe("-30.0 pts");
    expect(by["worst-trade"]?.detail).toContain("Week 3");
  });

  it("skips ties and trades where nobody lost or won", () => {
    const card: TransactionCard = {
      whatif: null,
      luck: null,
      regret: null,
      weeksGraded: 5,
      readAt: null,
      teamNames: {},
      profiles: [],
      teams: [],
      moves: [trade(2, null, 40, -40), trade(3, 1, 4, 3)],
    };
    const ids = buildAwards({ transactions: card }).map((a) => a.id);
    expect(ids).toEqual(["best-trade"]);
  });
});

describe("award thresholds", () => {
  const team = (moves: number, total: number) => ({ team: 1, trades: 0, waivers: 0, total, moves });
  const ids = (teams: TransactionCard["teams"], swing = 0): string[] =>
    buildAwards({
      transactions: {
        whatif: null,
        luck: null,
        regret: null,
        weeksGraded: 1,
        readAt: null,
        teamNames: {},
        profiles: [],
        teams,
        moves: [{ kind: "waiver", week: 1, winner: null, swing, sides: [side(1, swing)] }],
      },
    }).map((a) => a.id);

  it("needs 3 moves for busiest and a positive total for market", () => {
    expect(ids([team(2, 0)])).toEqual([]);
    expect(ids([team(3, 0)])).toEqual(["busiest"]);
    expect(ids([team(2, 0.1)])).toEqual(["market"]);
  });

  it("needs a positive swing for best pickup", () => {
    expect(ids([], 0)).toEqual([]);
    expect(ids([], 0.1)).toEqual(["best-pickup"]);
  });
});

describe("team names", () => {
  it("uses display names for transactions and raw names for other sections", () => {
    const awards = buildAwards({
      transactions: CARD,
      teamName: (t) => `Name${t}`,
      bench: [{ team: "Raw Bench", pointsLeft: 5, winsCost: 0 }],
    });
    expect(awards.find((a) => a.id === "best-trade")?.winner).toBe("Name3");
    expect(awards.find((a) => a.id === "bench")?.winner).toBe("Raw Bench");
  });
});

describe("your own team", () => {
  it("is marked in the cards and plain in the text to paste", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const teamName = (team: number): string => (team === 5 ? "Gurus" : `Team ${team}`);
    const { container } = render(<Recap input={{ transactions: CARD, teamName }} you={3} />);
    const yours = container.querySelector(".otr-yours") as HTMLElement;
    expect(yours.querySelector("h3")?.textContent).toBe("Your awards");
    expect(yours.textContent).toContain("Team 3");
    expect(yours.textContent).toContain("Best trade");
    const others = [...container.querySelectorAll(".otr-grid .otr-winner")];
    expect(others.length).toBeGreaterThan(0);
    expect(others.map((w) => w.textContent)).not.toContain("Team 3");
    expect(container.querySelectorAll(".otl-leadcard")).toHaveLength(1);
    fireEvent.click(screen.getByText("Copy as text"));
    await waitFor(() => expect(writeText).toHaveBeenCalled());
    expect(writeText.mock.calls[0]?.[0]).toContain("Team 3");
    expect(writeText.mock.calls[0]?.[0]).not.toContain("(you)");
  });
});

describe("a season with no award of yours", () => {
  it("leads with the first award", () => {
    const { container } = render(<Recap input={{ transactions: CARD }} you={99} />);
    expect(container.querySelector(".otr-yours")).toBeNull();
    expect(container.querySelector(".otl-leadcard .otl-kicker")?.textContent).toBe("Best trade");
  });
});

describe("Recap copy failures", () => {
  it("says so when there is no clipboard", () => {
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
    render(<Recap input={{ transactions: CARD }} />);
    fireEvent.click(screen.getByText("Copy as text"));
    expect(screen.getByText("Copying isn't available here.")).toBeTruthy();
  });

  it("says so when the browser refuses", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("no"));
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<Recap input={{ transactions: CARD }} />);
    fireEvent.click(screen.getByText("Copy as text"));
    await waitFor(() => expect(screen.getByText(/didn't allow copying/)).toBeTruthy());
  });
});

describe("recap boundaries", () => {
  const tradeCard = (a: number, b: number): TransactionCard => ({
    whatif: null,
    luck: null,
    regret: null,
    weeksGraded: 1,
    readAt: null,
    teamNames: {},
    profiles: [],
    teams: [],
    moves: [trade(1, 1, a, b)],
  });

  it("gives no best or worst trade for a zero gain side", () => {
    expect(buildAwards({ transactions: tradeCard(0, 0) })).toEqual([]);
    expect(buildAwards({ transactions: tradeCard(0.1, -0.1) }).map((a) => a.id)).toEqual([
      "best-trade",
      "worst-trade",
    ]);
  });

  it("needs positive bench points and words the wins cost", () => {
    const bench = (pointsLeft: number, winsCost: number) =>
      buildAwards({ bench: [{ team: "A", pointsLeft, winsCost }] });
    expect(bench(0, 0)).toEqual([]);
    expect(bench(0.1, 0)[0]?.detail).toBe("");
    expect(bench(5, 1)[0]?.detail).toBe("Cost 1 win.");
    expect(bench(5, 2)[0]?.detail).toBe("Cost 2 wins.");
  });

  it("keeps the first team on a tie", () => {
    const awards = buildAwards({
      bench: [
        { team: "First", pointsLeft: 10, winsCost: 0 },
        { team: "Second", pointsLeft: 10, winsCost: 0 },
      ],
    });
    expect(awards[0]?.winner).toBe("First");
  });

  it("writes zero without a plus and no trailing space for an empty detail", () => {
    const awards = buildAwards({
      transactions: {
        whatif: null,
        luck: null,
        regret: null,
        weeksGraded: 1,
        readAt: null,
        teamNames: {},
        profiles: [],
        teams: [{ team: 1, trades: 0, waivers: 0, total: 0, moves: 3 }],
        moves: [],
      },
      bench: [{ team: "A", pointsLeft: 0.04, winsCost: 0 }],
    });
    const text = recapText(awards);
    expect(text).toContain("Most bench points wasted: A (0.0 pts)\n".slice(0, -1));
    expect(text.endsWith("A (0.0 pts)")).toBe(true);
    expect(text).toContain("Most active manager: Team 1 (3 moves) Changed their");
    const zero = buildAwards({ transactions: tradeCard(0.04, -0.04) });
    expect(zero[0]?.stat).toBe("+0.0 pts");
  });
});

type Move = TransactionCard["moves"][number];
const gotSide = (over: Partial<Move["sides"][number]>): Move["sides"][number] => ({
  team: 1,
  gets: [],
  gives: [],
  gain: 0,
  weeks: 5,
  firstWeek: 1,
  getsPlayers: [],
  givesPlayers: [],
  trail: [],
  trailWeeks: [],
  ...over,
});
const cardOf = (moves: Move[]): TransactionCard => ({
  ...CARD,
  teams: [{ team: 1, trades: 40, waivers: 6, total: 46, moves: 2 }],
  moves,
});
const gradedTrade = (over: Partial<Move>): Move => ({
  kind: "trade",
  week: 2,
  winner: 1,
  swing: 64,
  sides: [gotSide({ gets: ["Star"], gain: 40 }), gotSide({ team: 2, gives: ["Star"], gain: -24 })],
  ...over,
});

describe("moves that bring no player, and trades with picks or money", () => {
  it("leaves no hole in the best trade when one side got no player", () => {
    const awards = buildAwards({ transactions: cardOf([gradedTrade({})]) });
    expect(awards.find((a) => a.id === "best-trade")?.detail).not.toContain("for .");
  });

  it("names no best or worst trade when picks or money changed hands", () => {
    for (const extra of [{ picks: 2 }, { money: true }]) {
      const ids = buildAwards({ transactions: cardOf([gradedTrade(extra)]) }).map((a) => a.id);
      expect(ids).not.toContain("best-trade");
      expect(ids).not.toContain("worst-trade");
    }
  });

  it("keeps a trade with picks out of the gap and trader tiles", () => {
    const got = cardOf([gradedTrade({ picks: 2 })]);
    const board = leaderboard({
      ...got,
      teams: got.teams.map((t) => ({ ...t, moves: 1, trades: t.team === 1 ? -20 : 20 })),
    });
    expect(board.biggestTrade).toBeNull();
    expect(leaderboard(cardOf([gradedTrade({})])).biggestTrade).not.toBeNull();
  });

  it("does not call a player who was only dropped the best pickup", () => {
    const got = cardOf([
      {
        kind: "free_agent",
        week: 3,
        winner: null,
        swing: 6,
        sides: [gotSide({ gives: ["Dropped Dan"], gain: 6 })],
      },
    ]);
    expect(leaderboard(got).bestPickup).toBeNull();
    expect(buildAwards({ transactions: got }).some((a) => a.id === "best-pickup")).toBe(false);
  });
});
