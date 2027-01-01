/** Leagues without weekly matchups (a guillotine league, or one played for total points), and
 * teams without players. */
import { render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup } from "@testing-library/preact";

import type { LineupOut, LuckTeamOut, TradeTeamOut } from "../src/core/api.gen";
import { loadRivalries } from "../src/league/load";
import { luckSentence, LuckPanel } from "../src/league/Luck";
import { leftLine } from "../src/league/matchup-words";
import { loadPlayoffOdds } from "../src/league/oddsLoad";
import { Stale } from "../src/league/Stale";
import { teamName } from "../src/league/TradePicker";

afterEach(cleanup);

const answer = (detail: string) => () =>
  Promise.resolve({ status: 409, json: () => Promise.resolve({ detail }) });
const TOKEN = "league-token-0123456789";

describe("a league whose teams don't play each other", () => {
  it("is a state, with nothing to try again and no wait for week 1", async () => {
    const odds = "Teams in this league don't play each other, so there are no playoff odds.";
    const which = { platform: "sleeper", leagueId: "5", username: "a" } as const;
    expect(await loadPlayoffOdds(answer(odds), "https://x.test", TOKEN, which)).toEqual({
      kind: "stale",
      message: odds,
    });
    const none = "Teams in this league don't play each other, so there are no rivalries.";
    expect(await loadRivalries(answer(none), "https://x.test", TOKEN, "sleeper", "5")).toEqual({
      kind: "stale",
      message: none,
    });
  });

  it("says so under a heading, on Luck too", () => {
    render(<Stale message="Teams in this league don't play each other, so there are none." />);
    expect(screen.getByRole("heading").textContent).toBe("No weekly matchups");
    cleanup();
    render(<LuckPanel luck={null} label={String} platform="sleeper" />);
    expect(screen.getByRole("heading").textContent).toBe("No weekly matchups");
    expect(screen.queryByText(/No finished games/)).toBeNull();
  });

  it("a league without playoffs says so under a heading", () => {
    render(<Stale message="This league has no playoffs, so there are no playoff odds." />);
    expect(screen.getByRole("heading").textContent).toBe("No playoffs");
  });

  it("has no record to put after a team's name", () => {
    const team = { label: "Team 4", mine: true, record: "0-0" } as TradeTeamOut;
    expect(teamName(team)).toBe("Team 4 (you)");
    expect(teamName({ ...team, record: "7-3" })).toBe("Team 4 (you) · 7-3");
  });
});

it("a team without players isn't called done", () => {
  const live = { left: 0, opponentLeft: 9 };
  const empty = { live, best: [{ slot: "QB", player: null }] } as unknown as LineupOut;
  expect(leftLine(empty)).toBe("Nobody is in your lineup. 9 of theirs left.");
  const played = { live, best: [{ slot: "QB", player: {} }] } as unknown as LineupOut;
  expect(leftLine(played)).toBe("You are done. 9 of theirs left.");
});

it("luck in words has no sign: 1.4 fewer, not -1.4 fewer", () => {
  const team = { wins: 5, losses: 5, ties: 0, expectedWins: 6.4 } as LuckTeamOut;
  expect(luckSentence({ ...team, luck: -1.4 })).toBe(
    "5-5: 1.4 wins fewer than its scores earned (6.4 expected)",
  );
  expect(luckSentence({ ...team, luck: 2.1 })).toContain("2.1 wins more");
});
