/** The team view (issue #2042): a team's disc opens it, and each part comes by itself. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, TradeLeagueOut, TransactionCard, WeekStory } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { browserTabHistory } from "../src/league/tab-history";
import { rosterOrder, TeamRoster } from "../src/league/TeamRoster";
import { teamMoves, weekGame } from "../src/league/TeamSheet";
import { TeamOpener, TeamTap, useLeaveTeam } from "../src/league/TeamTap";
import { loadTradeLeague } from "../src/league/trade-load";
import { takeCompareTeam, takeTradeTeam } from "../src/player/trade-wish";

afterEach(cleanup);

const teamLine = (team: number, wins: number, losses: number, pointsFor: number) => ({
  team,
  wins,
  losses,
  ties: 0,
  allPlayWins: 0,
  allPlayLosses: 0,
  allPlayTies: 0,
  expectedWins: wins,
  luck: 0,
  pointsFor,
  pointsAgainst: 190,
  byWeek: [],
});

const who = (playerId: string, name: string) => ({
  playerId,
  name,
  position: "RB",
  team: "KC",
});

const move = (kind: "trade" | "waiver", week: number, got: string) => ({
  kind,
  week,
  swing: 0,
  winner: null,
  sides: [
    {
      team: 2,
      gain: 0,
      gets: [got],
      getsPlayers: [who(got, got)],
      gives: ["Old Man"],
      givesPlayers: [who("9", "Old Man")],
      firstWeek: week,
      trail: [],
      trailWeeks: [],
      weeks: 0,
    },
  ],
});

const CARD = {
  luck: { weeks: [1], teams: [teamLine(1, 0, 1, 90), teamLine(2, 1, 0, 110)] },
  mine: 1,
  moves: [move("waiver", 2, "New Guy"), move("trade", 1, "Big Get")],
  profiles: [],
  readAt: null,
  regret: {
    weeks: 1,
    opponentsKnown: true,
    blunders: [],
    teams: [1, 2].map((team) => ({
      team,
      regret: 0,
      actual: 0,
      best: 0,
      winsLost: 0,
      weeks: [
        {
          week: 1,
          actual: team === 1 ? 90 : 110,
          best: 0,
          regret: 0,
          opponent: 3 - team,
          lostWin: false,
        },
      ],
    })),
  },
  teamNames: { "1": "My Guys", "2": "Sunday Scaries" },
  teams: [],
  weeksGraded: 1,
  whatif: null,
} as unknown as TransactionCard;

const ROSTERS = {
  deadlineAt: null,
  deadlineWeek: null,
  keepsPlayers: false,
  maxPlayers: 4,
  projectionsAt: null,
  week: 2,
  weeklySource: "Sleeper",
  weeksCounted: 9,
  teams: [
    {
      teamId: "2",
      label: "Sunday Scaries",
      mine: false,
      record: "1-0",
      tendency: null,
      reserve: [],
      players: [{ ...who("5", "Al Runner"), injury: null, rosPoints: 80 }],
    },
  ],
};

const STORY = {
  week: 1,
  guillotine: false,
  mine: 1,
  finishes: [],
  nextGames: [{ first: 2, second: 1 }],
  finishedWeeks: [1],
  games: [],
  table: [],
  awards: [],
  recap: { headline: "", chat: "", ai: "", games: [] },
} as unknown as WeekStory;

const score = (teamId: string, name: string, points: number) => ({
  teamId,
  name,
  points,
  left: 0,
  chance: null,
  projected: null,
});

const LINEUP = {
  week: 2,
  teamId: "1",
  team: "My Guys",
  opponent: "Sunday Scaries",
  around: {
    asOf: null,
    before: false,
    idle: [],
    ranked: [],
    games: [{ first: score("1", "My Guys", 80), second: score("2", "Sunday Scaries", 95.5) }],
  },
  best: [],
  changes: [],
  closeCalls: [],
  holes: [],
  notes: [],
} as unknown as LineupOut;

const RIVALRIES = {
  teams: [1, 2],
  myTeam: 1,
  pairs: [
    { teamA: 1, teamB: 2, winsA: 2, winsB: 1, ties: 0, pointsA: 300, pointsB: 250, streak: 2 },
  ],
  closest: [],
  blowouts: [],
  games: 3,
  seasons: 1,
  leftOut: 0,
  teamNames: {},
  readAt: null,
};

/** Each route's answer; a path not listed answers 500. */
function server(answers: Record<string, unknown>) {
  return vi.fn<LeagueFetch>((url: string) => {
    const path = new URL(url).pathname.split("/").pop() ?? "";
    const body = answers[path];
    return Promise.resolve({
      status: body === undefined ? 500 : 200,
      json: () => Promise.resolve(body ?? {}),
    });
  });
}

const ALL = {
  transactions: CARD,
  "trade-league": ROSTERS,
  story: STORY,
  lineup: LINEUP,
  rivalries: RIVALRIES,
};

const STORE = new Map<string, string>([
  ["ontheclock.league.v1", JSON.stringify({ username: "me", leagueId: "123456789012345678" })],
]);
const storage = {
  getItem: (key: string): string | null => STORE.get(key) ?? null,
  setItem: (key: string, value: string): void => void STORE.set(key, value),
  removeItem: (key: string): void => void STORE.delete(key),
};

const HISTORY = browserTabHistory(window);

function Page(props: {
  readonly fetch: LeagueFetch;
  readonly onOpenTab?: (id: string) => void;
  readonly view?: string;
}) {
  const leave = useLeaveTeam(props.onOpenTab ?? (() => undefined));
  return (
    <TeamOpener
      fetch={props.fetch}
      serverUrl="https://x.test"
      token="league-token-0123456789"
      platform="sleeper"
      storage={storage}
      now={() => 0}
      view={props.view ?? "standings"}
      tabHistory={HISTORY}
      onOpenTab={props.onOpenTab ?? (() => undefined)}
      leave={leave.leave}
    >
      {/* As a player's view asks for a tab. */}
      <button type="button" onClick={() => leave.open("waivers")}>
        Elsewhere
      </button>
      <ul>
        <li class="ot-taps">
          <TeamTap team={2} name="Sunday Scaries" />
        </li>
        <li class="ot-taps">
          <TeamTap team={1} name="My Guys (you)" mine />
        </li>
      </ul>
    </TeamOpener>
  );
}

const open = (name: string): void => {
  fireEvent.click(screen.getByRole("button", { name: `${name}, team details` }));
};
/** Its words, without the styles that stand in it. */
const text = (element: Element): string => {
  const copy = element.cloneNode(true) as Element;
  copy.querySelectorAll("style").forEach((style) => style.remove());
  return copy.textContent.replace(/\s+/g, " ").trim();
};
const part = async (name: string): Promise<string> =>
  text(await screen.findByRole("region", { name }));

describe("the team view", () => {
  it("is only the disc where there is no opener", () => {
    const { container } = render(<TeamTap team={2} name="Sunday Scaries" />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(container.querySelector(".ots-team")).not.toBeNull();
  });

  it("shows the team's record, week, players, season, moves and your record against it", async () => {
    const fetch = server(ALL);
    render(<Page fetch={fetch} />);
    expect(fetch).not.toHaveBeenCalled();
    open("Sunday Scaries");
    const view = await screen.findByRole("dialog", { name: "Sunday Scaries" });
    await waitFor(() => expect(text(view)).toContain("1-0 · 1st of 2"));
    expect(text(view)).toContain("110.0 points for, 190.0 against");
    expect(await part("Week 2")).toContain("Plays My Guys 95.5– to 80.0");
    await waitFor(async () => expect(await part("Players")).toContain("Al Runner"));
    expect(await part("Season")).toContain("Week 1Beat My Guys110.0– to 90.0");
    // This week's game is said above, not twice.
    expect(await part("Season")).not.toContain("next");
    const moves = await part("Moves");
    expect(moves.indexOf("Big Get")).toBeLessThan(moves.indexOf("New Guy"));
    expect(await part("Against you")).toContain("You are 2-1 against them, 300.0 points to 250.0.");
    expect(await part("Against you")).toContain("You have won the last 2.");
  });

  it("asks each route once, however many teams are opened", async () => {
    const fetch = server(ALL);
    render(<Page fetch={fetch} />);
    for (const name of ["Sunday Scaries", "My Guys", "Sunday Scaries"]) {
      open(name);
      const view = await screen.findByRole("dialog", { name });
      await waitFor(() => expect(text(view)).toContain("points for"));
      fireEvent.click(within(view).getByRole("button", { name: "Close" }));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    }
    for (const route of ["transactions", "trade-league", "story", "rivalries"])
      expect(fetch.mock.calls.filter(([url]) => url.includes(`/${route}`))).toHaveLength(1);
  });

  it("says Your team on your own, with a way to the lineup in place of the record", async () => {
    const onOpenTab = vi.fn();
    render(<Page fetch={server(ALL)} onOpenTab={onOpenTab} />);
    open("My Guys");
    const view = await screen.findByRole("dialog", { name: "My Guys" });
    await waitFor(() => expect(text(view)).toContain("Your team"));
    expect(within(view).queryByRole("region", { name: "Against you" })).toBeNull();
    expect(within(view).queryByRole("button", { name: "Trade with this team" })).toBeNull();
    fireEvent.click(within(view).getByRole("button", { name: "See your lineup" }));
    await waitFor(() => expect(onOpenTab).toHaveBeenCalledWith("lineup"));
  });

  it("opens Trades with the team picked, and Managers", async () => {
    const onOpenTab = vi.fn();
    render(<Page fetch={server(ALL)} onOpenTab={onOpenTab} />);
    open("Sunday Scaries");
    fireEvent.click(await screen.findByRole("button", { name: "Trade with this team" }));
    await waitFor(() => expect(onOpenTab).toHaveBeenCalledWith("trade"));
    expect(takeTradeTeam()).toBe("2");
  });

  it("offers the two side by side", async () => {
    const onOpenTab = vi.fn();
    render(<Page fetch={server(ALL)} onOpenTab={onOpenTab} />);
    open("Sunday Scaries");
    fireEvent.click(await screen.findByRole("button", { name: "Compare with mine" }));
    await waitFor(() => expect(onOpenTab).toHaveBeenCalledWith("two-teams"));
    expect(takeCompareTeam()).toBe(2);
  });

  it("lets a tab open after Back or a tab change closed the view", async () => {
    const onOpenTab = vi.fn();
    const fetch = server(ALL);
    const { rerender } = render(<Page fetch={fetch} onOpenTab={onOpenTab} />);
    const gone = () => waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    for (const closed of [
      () => window.history.back(),
      () => rerender(<Page fetch={fetch} onOpenTab={onOpenTab} view="luck" />),
    ]) {
      open("Sunday Scaries");
      await screen.findByRole("dialog", { name: "Sunday Scaries" });
      closed();
      await gone();
      onOpenTab.mockClear();
      fireEvent.click(screen.getByRole("button", { name: "Elsewhere" }));
      expect(onOpenTab).toHaveBeenCalledWith("waivers");
    }
  });

  it("leaves out a part that fails, and keeps the others", async () => {
    const { rivalries: _gone, transactions: _card, ...rest } = ALL;
    render(<Page fetch={server(rest)} />);
    open("Sunday Scaries");
    expect(await part("Week 2")).toContain("Plays My Guys");
    await waitFor(async () => expect(await part("Players")).toContain("Al Runner"));
    expect(screen.queryByRole("region", { name: "Moves" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Against you" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("has no opponents in a guillotine league, and says when the team went out", async () => {
    const story = {
      ...STORY,
      guillotine: true,
      nextGames: [],
      finishes: [{ team: 2, name: "Sunday Scaries", of: 2, place: 2, outWeek: 6 }],
    };
    render(<Page fetch={server({ story, "trade-league": ROSTERS, lineup: LINEUP })} />);
    open("Sunday Scaries");
    const view = await screen.findByRole("dialog", { name: "Sunday Scaries" });
    await waitFor(() => expect(text(view)).toContain("Out in week 6"));
    expect(within(view).queryByRole("region", { name: "Week 2" })).toBeNull();
    expect(within(view).queryByRole("region", { name: "Season" })).toBeNull();
    expect(within(view).queryByRole("button", { name: "Trade with this team" })).toBeNull();
  });

  it("opens on a recap from an older server, which lacks the newer lists", async () => {
    const { finishes: _f, nextGames: _n, ...story } = STORY;
    render(<Page fetch={server({ ...ALL, story })} />);
    open("Sunday Scaries");
    const view = await screen.findByRole("dialog", { name: "Sunday Scaries" });
    await waitFor(() => expect(text(view)).toContain("Al Runner"));
  });

  it("shows a team's name as text only", async () => {
    render(<Page fetch={server({})} />);
    open("Sunday Scaries");
    const view = await screen.findByRole("dialog", { name: "Sunday Scaries" });
    expect(view.querySelector("h2")?.children).toHaveLength(0);
  });
});

describe("the parts' numbers", () => {
  it("finds a team's game whichever side it is on, else your own opponent", () => {
    expect(weekGame(LINEUP, 2)).toEqual({ opponent: "My Guys", points: 95.5, against: 80 });
    expect(weekGame(LINEUP, 3)).toBeNull();
    const { around: _, ...alone } = LINEUP;
    expect(weekGame(alone, 1)).toEqual({
      opponent: "Sunday Scaries",
      points: null,
      against: null,
    });
  });

  it("lists trades first, then the last five pickups", () => {
    const moves = [1, 2, 3, 4, 5, 6, 7].map((week) => move("waiver", week, `p${week}`));
    const own = teamMoves([...moves, move("trade", 1, "t")], 2);
    expect(own.map((m) => [m.kind, m.week])).toEqual([
      ["trade", 1],
      ["waiver", 7],
      ["waiver", 6],
      ["waiver", 5],
      ["waiver", 4],
      ["waiver", 3],
    ]);
  });
});

/** Every file that still draws a disc that opens nothing, with why. A new page that lists
 * teams draws `TeamTap`; a disc that can't open goes here with its reason. */
const PLAIN_DISCS: Record<string, string> = {
  "yearbook/parts.tsx": "a book to print: nothing in it opens a team",
  "league/TeamTap.tsx": "the disc inside the button",
  "league/TeamSheet.tsx": "the head of the view itself",
  "league/LeagueChooser.tsx": "a league, not a team",
  "league/AllRosters.tsx":
    "the jump row: a button that scrolls to that column, whose disc opens it",
  "league/Switcher.tsx": "a league, not a team",
  "league/YahooChooser.tsx": "a league, not a team",
  "league/TradeTeams.tsx": "Trades, Teams: the row opens that team's players in place",
  "site/Answer.tsx": "search's answer: its button opens This week",
  "league/AllLeague.tsx": "All-league team: a row opens its player; the small disc marks his team",
  "league/AllLeagues.tsx": "your own teams in other leagues: a row opens that league",
  "league/FinishedLeagues.tsx": "a finished league's row",
  "league/HowItEnded.tsx": "the champion, above the table whose rows open each team",
  "league/BeforeDraft.tsx": "a draft spot",
  "scouting/ScoutingApp.tsx": "not a League page",
  "league/Profiles.tsx": "Managers: how each drafts, which the view links to",
  "league/Regret.tsx": "Lineup regret: not in the issue's list",
  "league/ResultBoard.tsx": "the picker's mark inside a traded pick's cell, too small to tap",
  "league/RegretYours.tsx": "Lineup regret, your own team: not in the issue's list",
  "league/ScheduleSwap.tsx": "What if, the schedule table: not in the issue's list",
  "league/WhatIf.tsx": "What if: not in the issue's list",
  "league/DraftVsReality.tsx": "Draft vs reality: not in the issue's list",
  "league/AwardCards.tsx": "Season recap: not in the issue's list",
  "league/RecapEnd.tsx": "Season recap, your own team: not in the issue's list",
  "league/OffSeason.tsx": "between seasons: no rosters to show",
  "league/PickWinners.tsx": "picks the winner of a game: the disc is inside that button",
  "league/TradePicker.tsx": "picks a side of a trade",
  "league/ScoreStrip.tsx": "the whole tile is a button",
  "league/ScorePin.tsx": "the whole pinned score is a button",
  "league/LuckLines.tsx": "a picker button that highlights a line",
  "league/Luck.tsx": "the wide table, whose discs a phone hides; the bars above open each team",
  "league/Transactions.tsx":
    "the season table, whose discs a phone hides; the leaderboard opens teams",
  "league/SeasonPreview.tsx": "the whole row is a button that opens the team's preview",
  "league/PlayoffOdds.tsx":
    "picker chips are buttons; your own disc is hidden from a screen reader",
  "league/WeekByWeek.tsx": "the score grid, whose discs a phone hides; the race opens each team",
  "league/PrizesEdit.tsx": "the disc in a tick box's label",
  "league/Bracket.tsx": "the bracket's games are hidden from a screen reader",
  "league/KnockedOut.tsx": "a team an older server gives no number for",
  "league/WaiverMoney.tsx": "rows of a sheet over the Waivers tab: no sheet over a sheet",
  "league/PreviewMatchup.tsx": "the preview sheet: no sheet over a sheet",
  "sunday/Card.tsx": "still to convert: Sunday on the TV",
};

describe("every team's disc", () => {
  it("opens its team, or says why not", () => {
    const files = import.meta.glob<string>("../src/**/*.tsx", {
      query: "?raw",
      import: "default",
      eager: true,
    });
    const plain = Object.entries(files)
      .filter(([, source]) => /<TeamDisc\b/.test(source))
      .map(([path]) => path.replace("../src/", ""));
    expect(plain.sort()).toEqual(Object.keys(PLAIN_DISCS).sort());
  });
});

describe("a team after the season", () => {
  const OVER = {
    ...ROSTERS,
    weeksCounted: 0,
    over: "This league's season ended after week 17.",
    teams: [
      {
        ...ROSTERS.teams[0]!,
        players: [
          { ...who("6", "Zed Unknown"), injury: null, rosPoints: 0 },
          { ...who("5", "Al Runner"), injury: null, rosPoints: 0, seasonPoints: 120.4 },
          { ...who("7", "Bo Better"), injury: null, rosPoints: 0, seasonPoints: 201 },
        ],
      },
    ],
  } as unknown as TradeLeagueOut;

  it("is ordered by the season's points, with no number where none is known", () => {
    expect(rosterOrder(OVER.teams[0]!, true).map((p) => p.name)).toEqual([
      "Bo Better",
      "Al Runner",
      "Zed Unknown",
    ]);
    render(
      <TeamRoster
        team={2}
        name="Sunday Scaries"
        rosters={{ loaded: { kind: "ok", league: OVER }, ask: () => undefined }}
      />,
    );
    const [first, , last] = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(first!.textContent).toContain("201 pts");
    expect(last!.textContent).not.toContain("pts");
    expect(screen.getByText(/^Points this season\./)).toBeTruthy();
  });

  it("is only given to a page that asks to look back", async () => {
    const answer = vi.fn<LeagueFetch>(() =>
      Promise.resolve({ status: 200, json: () => Promise.resolve(OVER) }),
    );
    const read = (lookBack?: boolean) =>
      loadTradeLeague(answer, "https://s", "t", "sleeper", "1", null, 1000, lookBack);
    expect(await read()).toEqual({ kind: "over", message: OVER.over });
    expect(await read(true)).toMatchObject({ kind: "ok" });
  });
});
