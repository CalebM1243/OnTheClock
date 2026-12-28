import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ClubStandingOut, NflStandingsOut, TradeLeagueOut } from "../src/core/api.gen";
import { loadStandings } from "../src/nflstandings/load";
import { myClubs } from "../src/nflstandings/mine";
import { StandingsView } from "../src/nflstandings/StandingsView";
import { nextWords, percentWords, recordWords, runWords } from "../src/nflstandings/words";

afterEach(cleanup);

const record = (wins: number, losses: number, ties = 0) => ({
  wins,
  losses,
  ties,
  percent: (wins + ties / 2) / Math.max(1, wins + losses + ties),
});

function club(team: string, place: number, more: Partial<ClubStandingOut> = {}): ClubStandingOut {
  return {
    team,
    conference: "AFC",
    division: "East",
    record: record(10 - place, place),
    home: record(5, 2),
    away: record(4, 3),
    inDivision: record(3, 1),
    inConference: record(7, 3),
    pointsFor: 320,
    pointsAgainst: 250,
    last: ["W", "L", "W"],
    run: "W1",
    playing: false,
    next: { week: 12, opponent: "KC", home: false, kickoff: null },
    place,
    level: false,
    conferencePlace: place,
    conferenceLevel: false,
    ...more,
  };
}

const TABLE: NflStandingsOut = {
  season: 2026,
  final: false,
  behind: false,
  clubs: [
    club("BUF", 1, { playing: true, conferencePlace: 2 }),
    club("MIA", 2, { level: true, conferencePlace: 1 }),
    club("NE", 2, { level: true }),
    club("NYJ", 4, { next: null }),
  ],
};

const clubCells = (table: HTMLElement) =>
  within(table)
    .getAllByRole("rowheader")
    .map((cell) => cell.textContent);

describe("the standings' words", () => {
  it("writes records, percents and runs as standings do", () => {
    expect(recordWords(record(10, 4))).toBe("10-4");
    expect(recordWords(record(7, 9, 1))).toBe("7-9-1");
    expect(percentWords(0.75)).toBe(".750");
    expect(percentWords(1)).toBe("1.000");
    expect(runWords("L2")).toBe("Lost 2");
    expect(runWords(null)).toBe("");
  });

  it("says the next game, or that one is on, or nothing", () => {
    expect(nextWords(club("BUF", 1))).toBe("Week 12: at Chiefs");
    expect(nextWords(club("BUF", 1, { playing: true }))).toBe("Playing now");
    expect(nextWords(club("BUF", 1, { next: null }))).toBe("");
  });
});

describe("the standings view", () => {
  it("draws a table per division with level clubs said", () => {
    render(<StandingsView standings={TABLE} mine={new Set(["MIA"])} />);
    expect(screen.getAllByRole("table")).toHaveLength(8);
    const rows = clubCells(screen.getByRole("table", { name: "AFC East" }));
    expect(rows[0]).toContain("Bills");
    expect(rows[0]).toContain("Playing now");
    expect(rows[1]).toContain("Dolphins, you have players here level");
    expect(screen.getByText("Clubs with your players")).toBeTruthy();
  });

  it("switches to the conferences in order of wins", () => {
    render(<StandingsView standings={TABLE} mine={new Set()} />);
    fireEvent.click(screen.getByRole("button", { name: "Conferences" }));
    expect(screen.getAllByRole("table")).toHaveLength(2);
    const rows = clubCells(screen.getByRole("table", { name: "AFC" }));
    expect(rows[0]).toContain("Dolphins");
    expect(screen.queryByText("Clubs with your players")).toBeNull();
  });

  it("says a final table and a game that may be missing", () => {
    render(<StandingsView standings={{ ...TABLE, final: true, behind: true }} mine={new Set()} />);
    expect(screen.getByRole("heading", { name: "2026 NFL standings, final" })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("may not be counted");
  });
});

it("finds your players' clubs under the letters the standings use", () => {
  const league = {
    teams: [
      { mine: false, players: [{ team: "KC" }] },
      { mine: true, players: [{ team: "WSH" }, { team: "JAC" }, { team: null }, { team: "SF" }] },
    ],
  } as unknown as TradeLeagueOut;
  expect([...myClubs(league)]).toEqual(["WAS", "JAX", "SF"]);
});

describe("the columns a phone leaves off", () => {
  it("are all shown on asking, and left off again", () => {
    render(<StandingsView standings={TABLE} mine={new Set()} />);
    const grid = () => document.querySelector(".onf-grid")!;
    expect(grid().hasAttribute("data-all")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "All columns" }));
    expect(grid().hasAttribute("data-all")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Fewer columns" }));
    expect(grid().hasAttribute("data-all")).toBe(false);
  });
});

describe("reading the standings", () => {
  const answer = (status: number, body: unknown) => () =>
    Promise.resolve(new Response(JSON.stringify(body), { status }));

  it("takes a whole answer and refuses an odd one", async () => {
    expect((await loadStandings(answer(200, TABLE), "https://x", "k")).kind).toBe("ok");
    expect((await loadStandings(answer(200, { season: "x" }), "https://x", "k")).kind).toBe(
      "problem",
    );
    expect((await loadStandings(answer(401, {}), "https://x", "k")).kind).toBe("needs-key");
    const down = await loadStandings(answer(503, { detail: "Couldn't read." }), "https://x", "k");
    expect(down.kind).toBe("problem");
  });
});
