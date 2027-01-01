import { openTab } from "./more-tabs";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import type { LuckOut, TransactionCard } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import type { LeagueFetch } from "../src/league/load";
import { LuckBars, LuckPanel, STANDINGS_NOTE, luckSentence, record } from "../src/league/Luck";
import { LuckLines, strongLines } from "../src/league/LuckLines";
import { signed } from "../src/league/signed-wins";
import { Transactions } from "../src/league/Transactions";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

afterEach(cleanup);

const TOKEN = "league-token-0123456789";

function team(id: number, luck: number, by: number[]): LuckOut["teams"][number] {
  return {
    team: id,
    wins: 5,
    losses: 4,
    ties: 0,
    allPlayWins: 40,
    allPlayLosses: 41,
    allPlayTies: 0,
    expectedWins: 5 - luck,
    luck,
    pointsFor: 1000.5,
    pointsAgainst: 990.25,
    byWeek: by,
  };
}

const LUCK: LuckOut = {
  weeks: [1, 2, 3],
  teams: [team(7, 1.6, [0.5, 1, 1.6]), team(2, 0, [0, 0.2, 0]), team(4, -1.4, [-0.3, -1, -1.4])],
};

const CARD: TransactionCard = {
  weeksGraded: 3,
  readAt: null,
  teams: [],
  moves: [],
  luck: LUCK,
  whatif: null,
  teamNames: { "7": "Little Lambs" },
  profiles: [],
  regret: null,
};

function serving(body: unknown, status = 200): LeagueFetch {
  return () => Promise.resolve({ status, json: () => Promise.resolve(body) });
}

const props = (fetch: LeagueFetch) => ({
  serverUrl: "https://example.test",
  fetch,
  token: TOKEN,
  platform: "espn" as const,
  leagueId: "555",
  onKey: () => undefined,
  as: "luck" as const,
});

describe("luck bars", () => {
  it("shows names whole, emoji too, and keeps every value beside its bar", () => {
    const names: Record<number, string> = {
      1: "W".repeat(30),
      2: "Kicker Club \u{1F62D}\u{1F62D}\u{1F62D}",
    };
    const teams = [
      { ...LUCK.teams[0]!, team: 1, luck: 3.2 },
      { ...LUCK.teams[0]!, team: 2, luck: -12.3 },
    ];
    const { container } = render(<LuckBars teams={teams} label={(t) => names[t]!} />);
    expect(container.textContent).toContain(names[1]);
    expect(container.textContent).toContain(names[2]);
    expect(container.textContent).not.toContain("\u2026");
    expect([...container.querySelectorAll(".otc-val")].map((v) => v.textContent)).toEqual([
      "+3.2",
      "-12.3",
    ]);
  });
});

describe("schedule luck", () => {
  it("formats numbers and sentences", () => {
    expect(signed(1.26)).toBe("+1.3");
    expect(signed(-0.04)).toBe("0.0");
    expect(signed(0)).toBe("0.0");
    expect(signed(-1.2)).toBe("-1.2");
    expect(record(5, 4, 0)).toBe("5-4");
    expect(record(5, 4, 1)).toBe("5-4-1");
    expect(luckSentence(LUCK.teams[0]!)).toContain("more than its scores earned");
    expect(luckSentence(LUCK.teams[2]!)).toContain("fewer than its scores earned");
    expect(luckSentence(LUCK.teams[2]!)).not.toMatch(/: [-+−]/); // "2.5 wins fewer", no sign
    expect(luckSentence(LUCK.teams[1]!)).toContain("as its scores earned");
  });

  it("shows the luckiest and unluckiest teams, both charts and the table", async () => {
    render(<Transactions {...props(serving(CARD))} />);
    await screen.findByText("Who the schedule helped and hurt");
    expect(screen.getByText("Luckiest").parentElement?.textContent).toContain("Little Lambs");
    expect(screen.getByText("Unluckiest").parentElement?.textContent).toContain("Team 4");
    const bars = screen.getByRole("list", { name: /Luck in wins by team/ });
    expect(bars.getAttribute("aria-label")).toContain("Little Lambs +1.6");
    expect(bars.getAttribute("aria-label")).toContain("Team 4 -1.4");
    expect(screen.getByRole("img", { name: /Cumulative luck by week/ })).toBeTruthy();
    const rows = within(screen.getByRole("table")).getAllByRole("row");
    expect(rows).toHaveLength(4);
    expect(rows[1]?.textContent).toContain("Little Lambs");
    expect(rows[1]?.textContent).toContain("+1.6");
    expect(rows[3]?.textContent).toContain("-1.4");
  });

  it("explains standings that differ from the weekly scores, without the week chart", () => {
    const differs: LuckOut = {
      ...LUCK,
      standingsDiffer: true,
      teams: LUCK.teams.map((t) => ({ ...t, byWeek: [] })),
    };
    render(<LuckPanel luck={differs} label={(t) => `T${t}`} />);
    expect(screen.getByText(STANDINGS_NOTE)).toBeTruthy();
    expect(screen.queryByText("How luck built up, week by week")).toBeNull();
    expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(4);
  });

  it("says so when no games are finished, and explains failures", async () => {
    render(<Transactions {...props(serving({ ...CARD, luck: null }))} />);
    await screen.findByText(/No finished games to compare yet/);
    cleanup();
    render(<LuckPanel luck={undefined} label={(t) => `T${t}`} />);
    expect(screen.getByText(/No finished games/)).toBeTruthy();
    cleanup();
    render(<Transactions {...props(serving({}, 500))} />);
    await screen.findByRole("alert");
    cleanup();
    render(<Transactions {...props(serving({}, 401))} />);
    await screen.findByText(/Enter your access key/);
  });

  it("draws one team and one week without breaking", () => {
    const one: LuckOut = { weeks: [1], teams: [team(1, 0, [0])] };
    const { container } = render(
      <>
        <LuckBars teams={one.teams} />
        <LuckLines luck={one} />
      </>,
    );
    expect(container.querySelectorAll("svg")).toHaveLength(1);
    expect(container.querySelectorAll(".otc-row")).toHaveLength(1);
    expect(container.textContent).not.toContain("NaN");
    for (const element of container.querySelectorAll("[d], [x], [y], [width]")) {
      for (const attribute of Array.from(element.attributes)) {
        expect(attribute.value).not.toContain("NaN");
      }
    }
  });

  it("draws at most four strong lines: luckiest, unluckiest, yours and the one tapped", () => {
    const teams = [3, 2, 1, 0, -1, -2].map((luck, i) => team(i + 1, luck, [0, luck]));
    const kinds = (mine: number | null, picked: number | null): string[] =>
      strongLines(teams, mine, picked).map((l) => `${l.team.team} ${l.kind}`);
    expect(kinds(null, null)).toEqual(["1 lucky", "6 unlucky"]);
    expect(kinds(3, 4)).toEqual(["1 lucky", "3 mine", "4 picked", "6 unlucky"]);
    // Yours keeps its color when it is the luckiest; a team that left the league is ignored.
    expect(kinds(1, 99)).toEqual(["1 mine", "6 unlucky"]);
    expect(kinds(6, 6)).toEqual(["1 lucky", "6 mine"]);
    expect(strongLines(teams.slice(0, 1), null, null)).toHaveLength(1);
  });

  it("names the strong lines at their ends, and a tap adds a team or takes it away", () => {
    const { container } = render(
      <LuckLines luck={LUCK} mine={4} label={(t) => `Team ${t}${t === 4 ? " (you)" : ""}`} />,
    );
    expect(screen.getByText("Team 4 (you)")).toBeTruthy();
    const ends = (): (string | null)[] =>
      [...container.querySelectorAll(".otl-luckline text")].map((t) => t.textContent);
    expect(ends()).toEqual(["7", "4"]);
    const two = screen.getByRole("button", { name: "Team 2" });
    fireEvent.click(two);
    expect(two.getAttribute("aria-pressed")).toBe("true");
    expect(ends()).toEqual(["7", "2", "4"]);
    expect(container.querySelectorAll(".otl-line-other")).toHaveLength(0);
    fireEvent.click(two);
    expect(ends()).toEqual(["7", "4"]);
  });

  it("opens from the Luck button on the league page", async () => {
    const store: TextStore = {
      getItem: (key) => (key === "ontheclock.league.espn.v1" ? "555" : null),
      setItem: () => undefined,
    };
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve({
        status: 200,
        json: () =>
          Promise.resolve(
            url.endsWith("/leagues") ? [{ leagueId: "555", season: 2026, readAt: "x" }] : CARD,
          ),
      });
    };
    render(
      <LeagueApp serverUrl="https://example.test" storage={store} fetch={fetch} now={() => 0} />,
    );
    fireEvent.click(screen.getByRole("button", { name: /^ESPN/ }));
    await openTab("Luck");
    await waitFor(() => expect(screen.getByText("Who the schedule helped and hurt")).toBeTruthy());
    expect(urls.some((u) => u.endsWith("/espn/leagues/555/transactions"))).toBe(true);
  });
});

const TRADE = {
  kind: "trade" as const,
  week: 3,
  winner: null,
  swing: 5,
  sides: [1, 2].map((team) => ({
    team,
    gets: ["One"],
    gives: ["Two"],
    gain: 5,
    weeks: 2,
    firstWeek: 3,
    getsPlayers: [],
    givesPlayers: [],
    trail: [5],
    trailWeeks: [3],
  })),
};

describe("empty Luck and What if pages by platform", () => {
  it("never shows a build command, even for an ESPN league with no history", async () => {
    for (const as of ["luck", "whatif"] as const) {
      const { container } = render(<Transactions {...props(serving({}, 404))} as={as} />);
      await screen.findByRole("alert");
      expect(container.textContent).not.toMatch(/npm/);
      cleanup();
    }
  });

  const sleeper = {
    ...props(serving({ ...CARD, luck: null, whatif: null })),
    platform: "sleeper" as const,
  };

  it("never mentions ESPN, the extension or npm in a Sleeper league", async () => {
    for (const as of ["luck", "whatif"] as const) {
      const { container } = render(<Transactions {...sleeper} as={as} />);
      await screen.findByText(/don't play each other|Nothing to undo yet/);
      expect(container.textContent).not.toMatch(/ESPN|extension|npm/i);
      cleanup();
    }
  });

  it("asks for no played week after a trade of three teams, which can't be undone", async () => {
    const [side] = TRADE.sides;
    const three = { ...TRADE, sides: [1, 2, 3].map((team) => ({ ...side, team })) };
    const card = { ...CARD, moves: [three], whatif: null };
    render(<Transactions {...props(serving(card))} as="whatif" />);
    expect(await screen.findByText("Nothing to undo yet")).toBeTruthy();
    expect(screen.queryByText("No games to replay yet")).toBeNull();
  });

  it("keeps the extension hint for ESPN, without a build command", async () => {
    for (const as of ["luck", "whatif"] as const) {
      const { container } = render(
        <Transactions
          {...props(serving({ ...CARD, moves: [TRADE], luck: null, whatif: null }))}
          as={as}
        />,
      );
      await screen.findByText(/No (finished games|games to replay)/);
      expect(container.textContent).toMatch(/extension/);
      expect(container.textContent).not.toMatch(/npm/);
      cleanup();
    }
  });
});
