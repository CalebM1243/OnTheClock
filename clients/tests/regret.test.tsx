import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { RegretOut } from "../src/core/api.gen";
import { PicturesFrom } from "../src/league/pics";
import { RegretPanel, efficiency, familyName, heat, perWeek } from "../src/league/Regret";

afterEach(cleanup);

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

function view(regret: RegretOut | null) {
  return render(<RegretPanel regret={regret} label={(team) => `Team ${team}`} />);
}

describe("lineup regret", () => {
  it("keeps the stand-in for an unnamed player whole", () => {
    expect(familyName("Unknown player", null)).toBe("Unknown player");
    expect(familyName("Justin Herbert", "QB")).toBe("Herbert");
  });

  it("shows the leaderboard, the week grid and the costliest week", () => {
    view(REGRET);
    expect(screen.getByText(/Left the most/)).toBeTruthy();
    expect(screen.getAllByText(/Team 4/).length).toBeGreaterThan(0);
    expect(screen.getByText(/87% of best lineup/)).toBeTruthy();
    expect(screen.getByText(/1 lost win/)).toBeTruthy();
    expect(screen.getByText(/1 loss would have been a win/)).toBeTruthy();
    const week = screen.getByText("Costliest weeks").closest("section");
    expect(week?.textContent).toMatch(/Sat.*Back 24\.1.*Played.*Wide 2\.6/);
    expect(week?.querySelector("[title='Ray Back']")).not.toBeNull();
    expect(week?.querySelector("img")).toBeNull(); // words only: no id to find a picture by
    expect(week?.querySelector("details")).toBeNull(); // everyone is on the row already
    expect(screen.getAllByText(/cost a win/).length).toBeGreaterThan(0);
    const grid = screen.getByRole("table");
    expect(grid.querySelectorAll("tbody tr")).toHaveLength(2);
    expect(grid.querySelector("td[title*='cost a win']")).not.toBeNull();
    // The same words without a mouse: for screen readers in the cell, for touch in the fold.
    expect(grid.querySelector("td .otl-sr")?.textContent).toMatch(/^\d+\.\d points/);
    expect(screen.getByText("Exact points").closest("details")?.textContent).toMatch(
      /Week \d+: \d+\.\d \(cost a win\)/,
    );
  });

  it("shows the two who mattered most on each side, and the rest in a fold", () => {
    const who = (playerId: string, name: string, points: number, position = "WR") => ({
      playerId,
      name,
      points,
      position,
      team: "DET",
    });
    const blunder = {
      ...REGRET.blunders[0]!,
      benchedPlayers: [
        who("1", "Amon-Ra St. Brown", 30),
        who("2", "Al Two", 20),
        who("3", "Al Three", 10),
      ],
      startedPlayers: [who("DET", "Detroit Lions", 0, "DEF")],
    };
    const { container } = render(
      <PicturesFrom platform="sleeper">
        <RegretPanel regret={{ ...REGRET, blunders: [blunder] }} label={(t) => `Team ${t}`} />
      </PicturesFrom>,
    );
    const names = [...container.querySelectorAll(".otb-name")].map((n) => n.textContent);
    expect(names).toEqual(["St. Brown", "Two", "Lions"]);
    expect(container.querySelectorAll(".otb-week img").length).toBeGreaterThan(0);
    expect(screen.getByText("Everyone in this swap").closest("details")?.textContent).toContain(
      "Al Three 10.0",
    );
  });

  it("says nobody played where the spot was empty, and shows three weeks first", () => {
    const blunders = Array.from({ length: 8 }, (_, i) => ({
      ...REGRET.blunders[0]!,
      week: i + 1,
      started: [],
    }));
    const { container } = view({ ...REGRET, blunders });
    expect(container.querySelectorAll(".otb-week")).toHaveLength(3);
    expect(screen.getAllByText("Nobody")).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", { name: "Show all 8 weeks" }));
    expect(container.querySelectorAll(".otb-week")).toHaveLength(8);
  });

  it("leaves out lost wins when the schedule was not read", () => {
    view({ ...REGRET, opponentsKnown: false });
    screen.getByText(/Left the most/);
    expect(screen.queryByText(/lost win/)).toBeNull();
  });

  it("says it doesn't apply in best ball, where the lineup sets itself", () => {
    view({ ...REGRET, bestBall: true });
    screen.getByText(/Best ball: Sleeper counts your best lineup by itself/);
    expect(screen.queryByText(/left the most on its bench/)).toBeNull();
  });

  it("says so when no week was scored", () => {
    view(null);
    expect(screen.getByText(/No lineups to compare yet/)).toBeTruthy();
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

describe("lineup regret tab", () => {
  it("is registered once, after What if, and reads the shared card", async () => {
    const { TABS } = await import("../src/league/tabs");
    const ids = TABS.map((t) => t.id);
    expect(ids.filter((id) => id === "regret")).toHaveLength(1);
    expect(ids.indexOf("regret")).toBe(ids.indexOf("whatif") + 1);
    expect(TABS.find((t) => t.id === "regret")?.label).toBe("Lineup regret");
  });
});

describe("one played week", () => {
  it("says 1 week, not 1 weeks", () => {
    view({ ...REGRET, weeks: 1 });
    expect(screen.getByText(/^pts in 1 week$/)).toBeTruthy();
    cleanup();
    view({ ...REGRET, weeks: 2 });
    expect(screen.getByText(/^pts in 2 weeks$/)).toBeTruthy();
  });
});
