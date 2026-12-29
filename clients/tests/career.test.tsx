import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CareerApp } from "../src/career/CareerApp";
import { headline, leagueLine, notCounted, record, winShare } from "../src/career/words";
import type { Career, CareerLeague, CareerTotals, EspnCareerLeague } from "../src/core/api.gen";
import { careerData } from "../src/share/career-card";

afterEach(cleanup);

const league = (over: Partial<CareerLeague> = {}): CareerLeague => ({
  leagueId: "1",
  season: "2025",
  name: "Sunday Club",
  kind: "counted",
  wins: 9,
  losses: 5,
  ties: 0,
  points: 1500,
  teams: 12,
  place: 2,
  pointsPlace: 3,
  playoffs: true,
  title: true,
  ...over,
});

const totals = (over: Partial<CareerTotals> = {}): CareerTotals => ({
  seasons: [
    { season: "2024", wins: 4, losses: 10, ties: 0 },
    { season: "2025", wins: 9, losses: 5, ties: 0 },
  ],
  leagues: 2,
  wins: 13,
  losses: 15,
  ties: 0,
  playoffs: 1,
  titles: 1,
  best: "2025",
  worst: "2024",
  apart: 0,
  leftOut: 0,
  taken: [{ playerId: "9", name: "Ace Runner", position: "RB", times: 3 }],
  ...over,
});

const career = (over: Partial<Career> = {}): Career => ({
  name: "made-up",
  read: 2,
  total: 2,
  older: 0,
  stopped: false,
  totals: totals(),
  leagues: [league(), league({ leagueId: "2", season: "2024", title: false, playoffs: false })],
  ...over,
});

const espnLeague = (over: Partial<EspnCareerLeague> = {}): EspnCareerLeague => ({
  leagueId: "77",
  name: "Friday Club",
  leftOut: false,
  seasons: [
    {
      season: "2026",
      wins: 8,
      losses: 4,
      ties: 0,
      pointsPerGame: 101.25,
      games: 12,
      champion: null,
    },
    { season: "2025", wins: 5, losses: 7, ties: 0, pointsPerGame: 90, games: 12, champion: null },
  ],
  ...over,
});

let espn: readonly EspnCareerLeague[] = [];
let espnStatus = 200;
afterEach(() => {
  espn = [];
  espnStatus = 200;
});

/** Sleeper's answers in turn; the returned mock counts only those asks. */
function page(...answers: readonly Career[]) {
  const sleeper = vi.fn(() => answers[Math.min(sleeper.mock.calls.length - 1, answers.length - 1)]);
  const fetch = vi.fn((url: string) => {
    const onEspn = url.endsWith("/api/v1/espn/career");
    const body = onEspn ? { leagues: espn } : sleeper();
    const status = onEspn ? espnStatus : 200;
    return Promise.resolve(new Response(JSON.stringify(body), { status }));
  });
  const kept = new Map<string, string>();
  const storage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  };
  render(<CareerApp serverUrl="https://example.test" storage={storage} fetch={fetch} />);
  return sleeper;
}

describe("the career's words", () => {
  it("says the whole career in one line", () => {
    expect(headline(totals({ wins: 131, losses: 98, titles: 3, leagues: 19 }))).toBe(
      "2 seasons, 19 leagues, 131 wins and 98 losses, 3 titles",
    );
    expect(headline(totals({ wins: 1, losses: 1, ties: 1, titles: 1, leagues: 1 }))).toContain(
      "1 league, 1 win and 1 loss, 1 tie, 1 title",
    );
  });

  it("counts a tie as half a win", () => {
    expect(winShare({ wins: 1, losses: 1, ties: 2 })).toBe(0.5);
    expect(winShare({ wins: 0, losses: 0, ties: 0 })).toBe(0);
    expect(record({ wins: 2, losses: 3, ties: 1 })).toBe("2-3-1");
  });

  it("says how each kind of league went", () => {
    expect(leagueLine(league())).toBe("9-5, 2nd of 12, champion");
    expect(leagueLine(league({ title: false, playoffs: false }))).toBe("9-5, 2nd of 12");
    expect(leagueLine(league({ kind: "apart" }))).toBe("Counted apart. Champion.");
    expect(leagueLine(league({ kind: "playing" }))).toBe("In progress");
    expect(leagueLine(league({ kind: "left_out" }))).toBe("Not counted");
  });

  it("says what was not counted", () => {
    expect(notCounted(totals())).toBeNull();
    expect(notCounted(totals({ apart: 2, leftOut: 1 }))).toBe(
      "2 best ball, guillotine or one-week leagues counted apart (titles still count). 1 league left out: never finished.",
    );
    expect(notCounted(totals(), 15)).toBe(
      "Only your newest leagues are read: 15 older ones left out.",
    );
  });
});

describe("the career card", () => {
  it("leaves league names out unless ticked, and counts the rest past six", () => {
    const won = Array.from({ length: 8 }, (_, i) => league({ leagueId: String(i) }));
    const hidden = careerData(totals(), won, false);
    expect(hidden.titles).toHaveLength(6);
    expect(hidden.more).toBe(2);
    expect(JSON.stringify(hidden)).not.toContain("Sunday Club");
    expect(careerData(totals(), won, true).titles?.[0]?.name).toBe("Sunday Club");
  });
});

describe("the career page", () => {
  it("shows the numbers, titles, seasons, players and leagues", async () => {
    page(career());
    expect(await screen.findByText(/^2 seasons, 2 leagues, 13 wins/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Titles" })).toBeTruthy();
    expect(screen.getByText(/64% won.*best/s)).toBeTruthy();
    expect(screen.getByText("Ace Runner")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Share" })).toBeTruthy();
    expect(screen.getByText("2024 · 9-5, 2nd of 12")).toBeTruthy();
  });

  it("shows the picture of a player you keep taking", async () => {
    page(career());
    await screen.findByText("Ace Runner");
    expect(
      document.querySelector('img[src*="sleepercdn.com/content/nfl/players/thumb/9.jpg"]'),
    ).toBeTruthy();
  });

  it("asks again while leagues are being read, and offers no card until then", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const fetch = page(career({ read: 1 }), career());
    expect(await screen.findByText("1 of 2 leagues read.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Share" })).toBeNull();
    await vi.advanceTimersByTimeAsync(1_100);
    await waitFor(() => expect(screen.queryByText("1 of 2 leagues read.")).toBeNull());
    expect(fetch).toHaveBeenCalledTimes(2);
    vi.useRealTimers();
  });

  it("offers to try again when Sleeper stopped answering", async () => {
    const fetch = page(career({ read: 1, stopped: true }));
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  });

  it("asks for a league first when no Sleeper name is kept", async () => {
    page(career({ name: null, read: 0, total: 0, totals: null, leagues: [] }));
    expect(await screen.findByText(/Choose one of your Sleeper leagues/)).toBeTruthy();
  });
});

const NOBODY = career({ name: null, read: 0, total: 0, totals: null, leagues: [] });

describe("ESPN seasons", () => {
  it("shows them alone, with no Sleeper name asked for first", async () => {
    espn = [espnLeague()];
    page(NOBODY);
    expect(await screen.findByRole("heading", { name: /^On ESPN, against/ })).toBeTruthy();
    expect(screen.getByText("13-11")).toBeTruthy();
    expect(screen.getByText("54% won, 2 seasons, 1 league")).toBeTruthy();
    expect(screen.getByText("2026 · 8-4 in 12 games, 101.3 points a game")).toBeTruthy();
    expect(screen.getByText(/Play on Sleeper too/)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Titles" })).toBeNull();
    expect(screen.getByRole("button", { name: "Share" })).toBeTruthy();
  });

  it("keeps them apart from Sleeper's, in one list of leagues", async () => {
    espn = [espnLeague({ name: null, leftOut: true })];
    page(career());
    expect(await screen.findByText(/^2 seasons, 2 leagues, 13 wins/)).toBeTruthy();
    expect(screen.getAllByText("ESPN league")).toHaveLength(2);
    expect(screen.getByText("2024 · 9-5, 2nd of 12")).toBeTruthy();
    expect(screen.getAllByText(/managers who left aren't counted/)).toHaveLength(2);
    expect(screen.queryByText(/Play on Sleeper too/)).toBeNull();
  });

  it("says when they didn't load, and keeps Sleeper's", async () => {
    espnStatus = 500;
    page(career());
    expect(await screen.findByText("Your ESPN seasons didn't load.")).toBeTruthy();
    expect(screen.getByText(/^2 seasons, 2 leagues/)).toBeTruthy();
  });

  it("puts both on the card, each with its own record", () => {
    const both = careerData(totals(), [league()], false, [espnLeague()]);
    expect(both.heading).toBe("ESPN and Sleeper");
    expect(both.record).toBe("13-15");
    expect(both.espn).toBe("ESPN, against managers still in: 13-11");
    const only = careerData(null, [], false, [espnLeague()]);
    expect(only).toMatchObject({ heading: "My career on ESPN", record: "13-11", titles: null });
  });
});

describe("ESPN titles", () => {
  const won = espnLeague({
    seasons: [
      {
        season: "2027",
        wins: 9,
        losses: 3,
        ties: 0,
        pointsPerGame: 100,
        games: 12,
        champion: true,
      },
      {
        season: "2026",
        wins: 3,
        losses: 9,
        ties: 0,
        pointsPerGame: 90,
        games: 12,
        champion: false,
      },
    ],
  });

  it("stand on the shelf, marked as ESPN's and since 2026", async () => {
    espn = [won];
    page(NOBODY);
    expect(await screen.findByRole("heading", { name: "Titles" })).toBeTruthy();
    expect(screen.getByText("ESPN champions are known since 2026.")).toBeTruthy();
    expect(screen.getByText(/^2027 · champion, 9-3/)).toBeTruthy();
  });

  it("are added to Sleeper's", async () => {
    espn = [won];
    page(career());
    expect(await screen.findByText(/2 titles$/)).toBeTruthy();
  });

  it("go on the card, named only when ticked", () => {
    expect(careerData(null, [], false, [won]).titles).toEqual([{ season: "2027", name: "ESPN" }]);
    const both = careerData(totals(), [league()], true, [won]);
    expect(both.titles?.map((t) => t.name)).toEqual(["Sunday Club", "Friday Club (ESPN)"]);
  });
});

describe("a first season", () => {
  const nothing = totals({
    seasons: [],
    leagues: 0,
    wins: 0,
    losses: 0,
    playoffs: 0,
    titles: 0,
    best: null,
    worst: null,
    taken: [],
  });
  const playing = league({ kind: "playing", title: false, season: "2026" });
  const first = (over: Partial<Career> = {}) =>
    career({ read: 1, total: 1, totals: nothing, leagues: [playing], ...over });
  const noZeros = () => {
    expect(screen.queryByText(/0 wins/)).toBeNull();
    expect(screen.queryByText("0 of 0")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Titles" })).toBeNull();
  };

  it("says so instead of zeros, offers no card, and links to the league", async () => {
    page(first());
    expect(await screen.findByText(/^Your first season is still on/)).toBeTruthy();
    noZeros();
    expect(screen.queryByRole("button", { name: "Share" })).toBeNull();
    expect(screen.getByRole("link", { name: "Sunday Club" }).getAttribute("href")).toBe(
      "/app/league/#week/sleeper/1/made-up",
    );
    expect(screen.getByText("2026 · In progress")).toBeTruthy();
  });

  it("shows the numbers once one league is finished", async () => {
    page(career({ totals: totals({ leagues: 1 }), leagues: [playing, league({ leagueId: "2" })] }));
    expect(await screen.findByText(/1 league,/)).toBeTruthy();
    expect(screen.queryByText(/first season/)).toBeNull();
    expect(screen.getByRole("button", { name: "Share" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Sunday Club" })).toBeNull();
  });

  it("says why where no league is of a counted kind, and keeps a title", async () => {
    const apart = league({ kind: "apart" });
    page(first({ totals: { ...nothing, apart: 1, titles: 1 }, leagues: [apart] }));
    expect(
      await screen.findByText(/^These leagues aren't counted here\. 1 best ball/),
    ).toBeTruthy();
    expect(screen.queryByText(/first season/)).toBeNull();
    expect(screen.getByRole("heading", { name: "Titles" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Share" })).toBeNull();
  });

  it("doesn't call it a first season beside an older league that wasn't counted", async () => {
    const old = league({ leagueId: "2", kind: "left_out", title: false });
    page(first({ read: 2, total: 2, leagues: [playing, old] }));
    expect(await screen.findByText("Your record goes here once this season ends.")).toBeTruthy();
  });

  it("shows ESPN seasons as before, with the sentence for Sleeper alone", async () => {
    espn = [espnLeague()];
    page(first());
    expect(await screen.findByRole("heading", { name: /^On ESPN, against/ })).toBeTruthy();
    expect(screen.getByText(/^Your first season is still on/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Share" })).toBeTruthy();
    noZeros();
  });

  it("says nothing of seasons while leagues are still being read", async () => {
    page(first({ read: 0, total: 3, leagues: [], stopped: true }));
    expect(await screen.findByText(/0 of 3 leagues read/)).toBeTruthy();
    expect(screen.queryByText(/first season/)).toBeNull();
    noZeros();
  });
});
