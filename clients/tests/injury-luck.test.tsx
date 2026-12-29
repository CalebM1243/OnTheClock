// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { InjuryLuckOut, InjuryTeamOut } from "../src/core/api.gen";
import { InjuryLuck, InjuryView } from "../src/league/InjuryLuck";
import { ordinal, placeWords, weeksWords } from "../src/league/injury-words";

afterEach(cleanup);

const hurt = (name: string, weeks: number[], points: number) => ({
  playerId: name,
  name,
  position: "RB",
  team: "KC",
  weeks,
  points,
});

const team = (id: number, points: number, place: number): InjuryTeamOut => ({
  team: id,
  name: `Side ${id}`,
  points,
  place,
  players: points === 0 ? [] : [hurt(`Back ${id}`, [3, 5], points)],
  tooFew: id === 2 ? [hurt("New Man", [3], 0)] : [],
  byWeek: {},
});

const luck: InjuryLuckOut = {
  season: 2026,
  teams: [team(1, 160, 1), team(2, 148.4, 2), team(3, 0, 3)],
  weeks: [1, 2, 3, 4, 5],
  missingWeeks: [6],
  worst: { team: 1, week: 3, points: 80 },
  matched: 40,
  unmatched: 2,
  mine: 2,
};

describe("the words", () => {
  it("says places and weeks", () => {
    expect([1, 2, 3, 4, 11, 12, 22].map(ordinal)).toEqual(
      ["1st", "2nd", "3rd", "4th", "11th", "12th", "22nd"], // prettier-ignore
    );
    expect(placeWords(1, 12)).toBe("the most of 12");
    expect(weeksWords([3])).toBe("week 3");
    expect(weeksWords([3, 5, 6])).toBe("weeks 3, 5 and 6");
    expect(weeksWords([1, 2, 3, 4, 5])).toBe("weeks 1 to 5");
  });
});

describe("the page", () => {
  it("says your sum and place, then opens a team", () => {
    render(<InjuryView luck={luck} />);
    screen.getByText("Injuries cost you about 148 points, 2nd most of 3.");
    screen.getByText("Side 1 lost about 80 points to injuries in week 3.");
    screen.getByText("40 of 42 players were found in the files.");
    screen.getByText("The injury files don't hold week 6 yet.");
    expect(screen.queryByText("Back 1")).toBeNull();
    const first = screen.getByRole("button", { name: /Side 1/ });
    fireEvent.click(first);
    expect(first.getAttribute("aria-expanded")).toBe("true");
    screen.getByText("Back 1");
  });

  it("names the team that lost most when no team is yours", () => {
    render(<InjuryView luck={{ ...luck, mine: null }} />);
    screen.getByText("Injuries cost Side 1 about 160 points, the most of 3.");
  });

  it("says so when no team has lost a point", () => {
    render(<InjuryView luck={{ ...luck, teams: [team(3, 0, 1)], worst: null }} />);
    screen.getByText("No team has lost points to injuries yet.");
  });

  it("draws no team rows while every team is on zero", () => {
    const zeros = [team(1, 0, 1), team(3, 0, 1)];
    render(<InjuryView luck={{ ...luck, teams: zeros, worst: null }} />);
    expect(screen.queryByText("Every team")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByText(/found in the files/)).toBeNull();
    cleanup();
    render(<InjuryView luck={{ ...luck, teams: zeros, worst: null, weeks: [] }} />);
    screen.getByText("This fills in as the season goes on.");
    expect(screen.queryByText(/Counted over/)).toBeNull();
  });

  it("says when the files can't be read", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response('{"detail":"down"}', { status: 503 }));
    render(
      <InjuryLuck
        serverUrl="https://server.test"
        fetch={fetch}
        token="k"
        platform="sleeper"
        leagueId="123"
        storage={{ getItem: () => null, setItem: () => undefined }}
      />,
    );
    await waitFor(() => screen.getByText(/The injury files can't be read right now/));
    expect(fetch.mock.calls[0]?.[0]).toContain("/api/v1/sleeper/leagues/123/injury-luck");
  });
});
