/** Draft a past year (#3108): the set-up, a draft with an undo, the season week by week, the
 * end, and a reload in the middle. Made-up players. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { PastYearBoard, PastYearPick, PastYearSeason } from "../src/core/api.gen";
import { choose, firstChoices, GOING_KEY, LAST, loadGoing } from "../src/past-year/choices";
import { spotsOf } from "../src/past-year/Draft";
import { PastYearApp } from "../src/past-year/PastYearApp";
import { beforeLine, endLine, record } from "../src/past-year/words";
import { pastYearCard } from "../src/share/past-year-card";
import { SETUP_KEY } from "../src/site/league-setup";

const PATTERN = ["RB", "WR", "WR", "RB", "TE", "WR", "RB", "QB"];
const BOARD: PastYearBoard = {
  seed: "abcdef0123456789",
  year: 2019,
  scoring: "ppr",
  teams: 8,
  seat: 2,
  rounds: 13,
  players: Array.from({ length: 170 }, (_, i) => ({
    id: `00-${i}`,
    name: `Player ${i}`,
    position: PATTERN[i % 8]!,
    club: i % 2 === 0 ? "OAK" : "KC",
    bye: 6,
    pick: i + 1.4,
    face: i === 1 ? "4034" : null,
  })),
  room: Array.from({ length: 170 }, (_, i) => i),
};

const pick = (no: number, over: Partial<PastYearPick> = {}): PastYearPick => ({
  no,
  round: no,
  seat: 2,
  player: `00-${no}`,
  name: `Player ${no}`,
  position: "RB",
  points: 100 + no,
  games: 12,
  draftedAs: no,
  finished: no + 7,
  ...over,
});

const TEAM = Array.from({ length: 13 }, (_, i) => pick(i + 1));
const table = (wins: number): PastYearSeason["weeks"][number]["table"] =>
  [2, 1, 3, 4, 5, 6, 7, 8].map((seat) => ({
    seat,
    wins: seat === 2 ? wins : 0,
    losses: 0,
    ties: seat === 2 ? 1 : 0,
    points: 500 - seat,
  }));
const LINEUP = [
  { slot: "QB", player: null, points: 0 },
  { slot: "RB", player: "00-1", points: 31.2 },
  { slot: "RB", player: "00-2", points: 9 },
];
const game = (home: number, away: number, winner: number | null) => ({
  home,
  away,
  homePoints: 100.5,
  awayPoints: 90,
  winner,
});
const SEASON: PastYearSeason = {
  year: 2019,
  champion: 3,
  place: 3,
  order: [3, 1, 2, 4, 5, 6, 7, 8],
  team: TEAM,
  best: pick(4, { name: "Late Gem", draftedAs: 20, finished: 2 }),
  worst: pick(1, { name: "Early Miss", finished: null }),
  passedOn: { mine: pick(3), man: pick(5, { name: "Gone Next", seat: 5, points: 250 }) },
  weeks: [
    {
      week: 1,
      playoffs: false,
      lineup: LINEUP,
      table: table(1),
      games: [game(2, 1, 2), game(3, 4, 3)],
    },
    { week: 13, playoffs: false, lineup: LINEUP, table: table(9), games: [game(3, 2, null)] },
    {
      week: 14,
      playoffs: true,
      lineup: LINEUP,
      table: table(9),
      games: [game(2, 3, 3), game(1, 4, 1)],
    },
    { week: 15, playoffs: true, lineup: LINEUP, table: table(9), games: [game(3, 1, 3)] },
  ],
};

function memory(kept: Record<string, string> = {}) {
  const held = new Map(Object.entries(kept));
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
    removeItem: (key: string) => void held.delete(key),
  };
}

interface Call {
  readonly url: string;
  readonly body: unknown;
}

function server(board: PastYearBoard = BOARD, closed: readonly string[] = []) {
  const calls: Call[] = [];
  const answer = (status: number, body: unknown) =>
    Promise.resolve({ status, ok: status === 200, json: () => Promise.resolve(body) } as Response);
  const fetch = (url: string, init: { body?: string }) => {
    calls.push({ url, body: init.body === undefined ? null : JSON.parse(init.body) });
    if (url.endsWith("/drafts")) return answer(200, { drafts: BEFORE });
    if (closed.some((c) => url.includes(c))) return answer(503, { detail: "closed" });
    return answer(200, url.endsWith("/season") ? SEASON : board);
  };
  return { calls, fetch };
}

const BEFORE = [1, 4, 1].map((place, i) => ({
  year: 2020 + i,
  scoring: "ppr" as const,
  teams: 12,
  place,
  wins: 9,
  losses: 5,
  ties: 0,
  at: `2027-03-0${i + 1}T00:00:00Z`,
}));

const open = (fetch: ReturnType<typeof server>["fetch"], storage = memory()) => {
  storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(20) }));
  return render(
    <PastYearApp serverUrl="https://x.test" storage={storage} fetch={fetch as never} />,
  );
};
const press = (name: string | RegExp): void => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const heading = (name: string | RegExp) => screen.findByRole("heading", { name });

async function draftAll(): Promise<void> {
  for (let i = 0; i < 13; i++)
    fireEvent.click(screen.getAllByRole("button", { name: /^Draft Pl/ })[0]!);
  await heading("Your team is drafted");
  // A finished draft shows the team, not who is left.
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "My team" }).getAttribute("aria-pressed")).toBe(
      "true",
    ),
  );
}

beforeEach(() => sessionStorage.clear());
afterEach(cleanup);

describe("the set-up", () => {
  it("fits its choices together", () => {
    const first = { year: null, scoring: "half", teams: 12, seat: 11 } as const;
    expect(choose(first, { year: 2017 }).scoring).toBe("ppr");
    expect(choose(first, { year: 2018 }).scoring).toBe("half");
    expect(choose(first, { teams: 10 }).seat).toBe(0);
    expect(choose(first, { teams: 12 }).seat).toBe(11);
  });

  it("starts with the person's own league where it fits", () => {
    expect(firstChoices(memory())).toEqual({ year: null, scoring: "ppr", teams: 12, seat: 0 });
    const own = (teams: number) =>
      firstChoices(memory({ [SETUP_KEY]: JSON.stringify({ teams, scoring: "half", slot: 7 }) }));
    expect(own(10)).toMatchObject({ teams: 10, scoring: "half", seat: 7 });
    expect(own(14)).toMatchObject({ teams: 12, scoring: "half", seat: 0 });
  });

  it("says how the earlier ones went, and what half PPR doesn't have", async () => {
    open(server().fetch);
    await screen.findByText("3 past years drafted, 2 titles.");
    expect(screen.getByText(/No kickers or defenses/)).toBeTruthy();
    press("2016");
    expect(screen.queryByRole("button", { name: "Half PPR" })).toBeNull();
    expect(screen.getByText("Half PPR starts with 2018.")).toBeTruthy();
  });

  it("asks for what was chosen", async () => {
    const { calls, fetch } = server();
    open(fetch);
    press("2019");
    press("Standard");
    press("8");
    press("Start the draft");
    await heading(/^Your pick, round 1/);
    const asked = new URL(calls.find((c) => c.url.includes("?"))!.url).searchParams;
    expect(Object.fromEntries(asked)).toEqual({
      year: "2019",
      scoring: "std",
      teams: "8",
      seat: "0",
    });
  });

  it("says a year can't be opened, and offers another", async () => {
    open(server(BOARD, ["year=2017"]).fetch);
    press("2017");
    press("Start the draft");
    await heading("2017 can't be opened just now");
    press("Choose another year");
    expect(screen.getByRole("button", { name: "2017", pressed: true })).toBeTruthy();
  });
});

describe("the draft", () => {
  it("shows a tapped player's row larger, takes a pick back, and gives no advice", async () => {
    open(server().fetch);
    press("Start the draft");
    await heading("Your pick, round 1 (2 overall)");
    expect(screen.queryByRole("button", { name: "Draft Player 0" })).toBeNull(); // went first
    fireEvent.click(screen.getByRole("button", { name: /^Player 2 / }));
    expect(screen.getByText("Team that year").nextSibling?.textContent).toBe("OAK");
    expect(screen.queryByRole("dialog")).toBeNull();
    press("Draft Player 2");
    await heading("Your pick, round 2 (15 overall)");
    press("Undo my last pick");
    await heading("Your pick, round 1 (2 overall)");
    expect(screen.getByRole("button", { name: "Draft Player 2" })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/recommend|suggest|Handcuff would/i);
  });

  it("finds by name and position", async () => {
    open(server().fetch);
    press("Start the draft");
    await heading(/^Your pick/);
    fireEvent.input(screen.getByLabelText("Find a player"), { target: { value: "player 15" } });
    const rows = () =>
      screen.getAllByRole("button", { name: /^Draft Pl/ }).map((b) => b.getAttribute("aria-label"));
    expect(rows()).toHaveLength(11);
    press("QB");
    expect(rows()).toEqual(["Draft Player 15", "Draft Player 151", "Draft Player 159"]);
  });

  it("never says a surprise year before the end", async () => {
    open(server({ ...BOARD, year: null }).fetch);
    press("Start the draft");
    await heading(/^Your pick/);
    await draftAll();
    press("Play the season");
    await heading("Week 1");
    expect(document.body.textContent).not.toContain("2019");
    press("Show me the end");
    await screen.findByText("The year was 2019");
  });

  it("puts each pick in the first spot it fits", () => {
    const spots = spotsOf(["RB", "QB", "RB", "RB", "QB", "TE", "TE"], 13);
    expect(spots.slice(0, 9)).toEqual([
      ["QB", 1],
      ["RB", 0],
      ["RB", 2],
      ["WR", null],
      ["WR", null],
      ["TE", 5],
      ["FLEX", 3],
      ["FLEX", 6],
      ["Bench", 4],
    ]);
  });
});

describe("the season", () => {
  it("goes week by week, to the playoffs and to the end", async () => {
    const { calls, fetch } = server();
    open(fetch);
    press("2019");
    press("Start the draft");
    await heading(/^Your pick/);
    await draftAll();
    press("Play the season");
    await heading("Week 1");
    const sent = calls.find((c) => c.url.endsWith("/season"))!.body as Record<string, unknown>;
    expect(sent).toMatchObject({ seed: BOARD.seed, year: 2019, teams: 8, seat: 2 });
    expect(sent.picks).toHaveLength(13);
    expect(screen.getByText("Won")).toBeTruthy();
    expect(screen.getByText("Your best: Player 1, 31.2 points.")).toBeTruthy();
    expect(screen.getByText("Nobody could play")).toBeTruthy();
    press("Next week");
    await heading("Week 13");
    expect(screen.getByText("Tied")).toBeTruthy();
    expect(within(screen.getByRole("table")).getByText("9-0-1")).toBeTruthy();
    press("Skip to the playoffs");
    await heading("Week 14");
    expect(screen.queryByRole("button", { name: "Skip to the playoffs" })).toBeNull();
    press("Next week");
    await screen.findByText("You lost the semifinal, so you watch this one.");
    press("See how it ended");
    await heading("You came 3rd of 8");
    expect(screen.getByText(/Team 3 won the title/)).toBeTruthy();
    expect(screen.getByText("Round 4. Drafted as RB20, finished RB2.")).toBeTruthy();
    expect(screen.getByText("Round 1. Drafted as RB1, didn't play.")).toBeTruthy();
    // His picture is under Sleeper's number; nobody is asked for nflverse's.
    expect(document.querySelector('.otpy-table img[src*="/thumb/4034.jpg"]')).not.toBeNull();
    expect(document.querySelector('img[src*="00-"]')).toBeNull();
    expect(screen.getByText(/250\.0 points, taken 2 picks after your Player 3/)).toBeTruthy();
    press("Same year again");
    await heading(/^Your pick, round 1/);
    const boards = calls.filter((c) => c.url.includes("?"));
    expect(boards.at(-1)!.url).toContain("year=2019");
    expect(boards.at(-1)!.url).not.toContain("seed");
  });

  it("goes on after a reload where it was", async () => {
    const { calls, fetch } = server();
    const first = open(fetch);
    press("Start the draft");
    await heading(/^Your pick/);
    press("Draft Player 2");
    await heading(/^Your pick, round 2/);
    first.unmount();
    open(fetch);
    await heading("Your pick, round 2 (15 overall)");
    expect(calls.at(-1)!.url).toContain(`seed=${BOARD.seed}`);
    press("Start over");
    await waitFor(() => expect(sessionStorage.getItem(GOING_KEY)).toBeNull());
    expect(screen.getByRole("button", { name: "Start the draft" })).toBeTruthy();
  });

  it("says up to which year a surprise was drawn, the same after a new season", async () => {
    const { calls, fetch } = server({ ...BOARD, year: null });
    const first = open(fetch);
    press("Start the draft");
    await heading(/^Your pick/);
    expect(calls.at(-1)!.url).toContain(`through=${LAST}`);
    await waitFor(() => expect(sessionStorage.getItem(GOING_KEY)).not.toBeNull());
    const kept = JSON.parse(sessionStorage.getItem(GOING_KEY)!) as Record<string, unknown>;
    first.unmount();
    sessionStorage.setItem(GOING_KEY, JSON.stringify({ ...kept, through: 2020 }));
    open(fetch);
    await heading(/^Your pick/);
    expect(calls.at(-1)!.url).toContain("through=2020");
    await draftAll();
    press("Play the season");
    await heading("Week 1");
    const sent = calls.find((c) => c.url.endsWith("/season"))!.body;
    expect(sent).toMatchObject({ year: null, through: 2020 });
  });

  it("starts over on what it can't read", () => {
    const kept = (text: string) => loadGoing(memory({ [GOING_KEY]: text }));
    const good = {
      choices: { year: 2019, scoring: "ppr", teams: 8, seat: 0 },
      seed: BOARD.seed,
      picks: [1],
      weeks: null,
    };
    // Kept before a draft said its last year: the one there was then.
    expect(kept(JSON.stringify(good))).toEqual({ ...good, through: 2025 });
    for (const bad of ["{", "null", "{}", JSON.stringify({ ...good, seed: "<b>" })]) {
      expect(kept(bad)).toBeNull();
    }
    expect(kept(JSON.stringify({ ...good, picks: ["x"] }))).toBeNull();
    expect(kept(JSON.stringify({ ...good, choices: { ...good.choices, year: 2030 } }))).toBeNull();
  });
});

describe("the words", () => {
  it("counts years and titles", () => {
    expect(beforeLine(BEFORE.slice(1, 2))).toBe("1 past year drafted, no title yet.");
    expect(beforeLine(Array.from({ length: 20 }, () => BEFORE[0]!))).toBe(
      "Your last 20 past years, 20 titles.",
    );
    expect(record({ wins: 8, losses: 5, ties: 1 })).toBe("8-5-1");
    expect(endLine({ ...SEASON, place: 1 }, 8)).toBe("You won the title");
  });

  it("tells the picture in words", () => {
    const { alt } = pastYearCard({ season: SEASON, teams: 8, seat: 2 });
    expect(alt).toContain("I drafted 2019. 3rd of 8, 9-0-1, 498.0 points. Player 1 RB8,");
  });
});
