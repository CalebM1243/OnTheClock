import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { AwardsOut } from "../src/core/api.gen";
import { takeAskedWeek } from "../src/league/asked-week";
import { finding, weeksSaid } from "../src/league/award-words";
import { AwardsView } from "../src/league/Awards";
import { shelfCard, shownBadges } from "../src/share/shelf-card";

const AWARDS: AwardsOut = {
  season: 2026,
  finishedWeeks: [1, 2, 3, 4],
  missingWeeks: [2],
  mine: 2,
  leaders: [{ kind: "toughest_loss", teams: [1], count: 3 }],
  teams: [
    {
      team: 1,
      name: "Gravy Boat",
      total: 3,
      badges: [{ kind: "toughest_loss", weeks: [1, 3, 4] }],
    },
    {
      team: 2,
      name: "Punt Intended",
      total: 3,
      badges: [
        { kind: "high_score", weeks: [1, 3] },
        { kind: "low_score", weeks: [4] },
      ],
    },
  ],
};

afterEach(cleanup);

describe("the awards shelf", () => {
  it("says who has had the worst luck, and nothing when two are level", () => {
    expect(finding(AWARDS)).toBe("Nobody has been unluckier than Gravy Boat: 3 of 4.");
    const level = [{ kind: "toughest_loss", teams: [1, 2], count: 3 }];
    expect(finding({ ...AWARDS, leaders: level })).toBeNull();
    expect(weeksSaid([3])).toBe("week 3");
    expect(weeksSaid([3, 9, 12])).toBe("weeks 3, 9 and 12");
  });

  it("keeps each team disc's tap to its own shelf", () => {
    const { container } = render(<AwardsView awards={AWARDS} />);
    const heads = [...container.querySelectorAll("section .otl-half-team")];
    expect(heads.length).toBeGreaterThan(0);
    for (const head of heads) expect(head.classList.contains("ot-taps")).toBe(true);
  });

  it("puts yours first, opens a badge into its weeks and asks for that recap", () => {
    render(<AwardsView awards={AWARDS} />);
    const [first] = screen.getAllByRole("heading", { level: 3 });
    expect(first?.textContent).toBe("Punt Intended");
    expect(screen.getByText("Not counted: week 2.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "2 Highest score" }));
    expect(screen.getByText(/Highest score: weeks 1 and 3\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: "Recap of week 3" }));
    expect(takeAskedWeek()).toBe(3);
  });

  it("leaves the bad ones off the picture unless asked", () => {
    const shelf = AWARDS.teams[1]!;
    expect(shownBadges(shelf, false).map((b) => b.kind)).toEqual(["high_score"]);
    expect(shelfCard(shelf, 2026, false).alt).not.toContain("Lowest score");
    expect(shelfCard(shelf, 2026, true).alt).toContain("Lowest score: 1");
  });
});
