import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { Recap } from "../src/league/Recap";
import { buildAwards, recapText } from "../src/league/recap";

afterEach(cleanup);

const CARD: TransactionCard = {
  weeksGraded: 9,
  readAt: null,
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
        { team: 3, gets: ["Star"], gives: ["A", "B"], gain: 28, weeks: 8 },
        { team: 5, gets: ["A", "B"], gives: ["Star"], gain: -18, weeks: 8 },
      ],
    },
    {
      kind: "waiver",
      week: 2,
      winner: null,
      swing: 12,
      sides: [{ team: 3, gets: ["Wire"], gives: [], gain: 12, weeks: 9 }],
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
