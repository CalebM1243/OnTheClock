import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { RegretOut, TransactionCard } from "../src/core/api.gen";
import { Regret, efficiency, heat, perWeek } from "../src/league/Regret";
import type { LeagueFetch } from "../src/league/load";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";

const REGRET: RegretOut = {
  weeks: 2,
  opponentsKnown: true,
  teams: [
    {
      team: 4,
      regret: 26.5,
      actual: 173.5,
      best: 200,
      winsLost: 1,
      weeks: [
        { week: 1, actual: 80, best: 85, regret: 5, opponent: 2, lostWin: false },
        { week: 2, actual: 93.5, best: 115, regret: 21.5, opponent: 2, lostWin: true },
      ],
    },
    {
      team: 2,
      regret: 3,
      actual: 197,
      best: 200,
      winsLost: 0,
      weeks: [
        { week: 1, actual: 100, best: 100, regret: 0, opponent: 4, lostWin: false },
        { week: 2, actual: 97, best: 100, regret: 3, opponent: 4, lostWin: false },
      ],
    },
  ],
  blunders: [
    {
      team: 4,
      week: 2,
      regret: 21.5,
      benched: ["Ray Back 24.1"],
      started: ["Wes Wide 2.6"],
      lostWin: true,
    },
  ],
};

function card(regret: RegretOut | null): TransactionCard {
  return { moves: [], teams: [], weeksGraded: 2, readAt: null, whatif: null, regret };
}

function view(body: TransactionCard, status = 200) {
  const fetch: LeagueFetch = () => Promise.resolve({ status, json: () => Promise.resolve(body) });
  return render(
    <Regret
      serverUrl="https://example.test"
      fetch={fetch}
      token={TOKEN}
      platform="espn"
      leagueId="555"
    />,
  );
}

describe("lineup regret", () => {
  it("shows the leaderboard, the week grid and the costliest week", async () => {
    view(card(REGRET));
    expect(await screen.findByText(/left the most on its bench/)).toBeTruthy();
    expect(screen.getAllByText(/Team 4/).length).toBeGreaterThan(0);
    expect(screen.getByText(/87% of its best lineup/)).toBeTruthy();
    expect(screen.getByText(/1 lost win/)).toBeTruthy();
    expect(screen.getByText(/1 loss would have been a win/)).toBeTruthy();
    expect(screen.getByText("Sat: Ray Back 24.1")).toBeTruthy();
    expect(screen.getByText("Started instead: Wes Wide 2.6")).toBeTruthy();
    expect(screen.getByText(/cost a win/)).toBeTruthy();
    const grid = screen.getByRole("table");
    expect(grid.querySelectorAll("tbody tr")).toHaveLength(2);
    expect(grid.querySelector("td[title*='cost a win']")).not.toBeNull();
  });

  it("leaves out lost wins when the schedule was not read", async () => {
    view(card({ ...REGRET, opponentsKnown: false }));
    await screen.findByText(/left the most on its bench/);
    expect(screen.queryByText(/lost win/)).toBeNull();
  });

  it("says so when no week was scored", async () => {
    view(card(null));
    expect(await screen.findByText(/No lineups to compare yet/)).toBeTruthy();
  });

  it("shows a problem with a way to try again", async () => {
    view(card(null), 500);
    const retry = await screen.findByRole("button", { name: "Try again" });
    fireEvent.click(retry);
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
  });

  it("works out efficiency, per-week regret and heat", () => {
    const team = REGRET.teams[0]!;
    expect(efficiency(team)).toBe(87);
    expect(efficiency({ actual: 0, best: 0 })).toBe(100);
    expect(perWeek(team)).toBeCloseTo(13.25);
    expect(heat(5, 10)).toBe(0.5);
    expect(heat(50, 10)).toBe(1);
    expect(heat(-1, 10)).toBe(0);
    expect(heat(1, 0)).toBe(0);
  });
});
