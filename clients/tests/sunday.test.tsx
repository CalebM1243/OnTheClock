// Sunday on the TV (issue #2150): every matchup of the league on a big screen.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AroundOut, LineupOut, TeamScoreOut } from "../src/core/api.gen";
import { AroundLeague } from "../src/league/AroundLeague";
import { LIVE_MS } from "../src/league/live-pace";
import { BEST_MS, Board, HIDE_MS, SHIFT_MS } from "../src/sunday/Board";
import { COUNT_MS, useCounting } from "../src/sunday/Card";
import {
  allOver,
  bestOf,
  cardsOf,
  closest,
  MOVING_MS,
  OVER_MS,
  pointsOf,
  sundayPace,
  TURN_MS,
  turnsOf,
} from "../src/sunday/scores";
import { SundayApp } from "../src/sunday/SundayApp";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
});

const NOW = Date.parse("2026-12-27T21:00:00Z");

const side = (
  id: number,
  points: number | null,
  left: number | null,
  chance: number | null = null,
): TeamScoreOut => ({
  teamId: String(id),
  name: `Team ${id}`,
  points,
  left,
  projected: null,
  chance,
});

/** A league of `teams` in games, all under way: game n is a little closer than game n - 1. */
function league(teams: number, change: Partial<AroundOut> = {}): AroundOut {
  const games = Array.from({ length: teams / 2 }, (_, at) => ({
    first: side(at * 2 + 1, 40 + at, 3, 0.9 - at * 0.03),
    second: side(at * 2 + 2, 30 + at, 4, 0.1 + at * 0.03),
  }));
  return { games, ranked: [], idle: [], asOf: null, before: false, ...change };
}

const lineup = (around: AroundOut | undefined): LineupOut =>
  ({
    week: 16,
    holes: [],
    changes: [],
    closeCalls: [],
    best: [],
    notes: [],
    team: "Team 1",
    teamId: "1",
    around,
  }) as unknown as LineupOut;

describe("what the screen shows", () => {
  it.each([8, 12, 16])("has one turn for %i teams, the closest game first", (teams) => {
    const { lead, turns } = turnsOf(cardsOf(league(teams)), 0);
    expect(lead?.[0].teamId).toBe(String(teams - 1));
    expect(turns).toHaveLength(1);
    expect(turns[0]).toHaveLength(teams / 2 - 1);
  });

  it("goes in two turns from 18 teams, every game in one of them", () => {
    const { lead, turns } = turnsOf(cardsOf(league(20)), 0);
    expect(turns).toHaveLength(2);
    expect(turns.map((turn) => turn.length)).toEqual([5, 4]);
    expect(new Set([lead, ...turns.flat()]).size).toBe(10);
  });

  it("counts the teams with no game toward a large league", () => {
    expect(turnsOf(cardsOf(league(16)), 2).turns).toHaveLength(2);
  });

  it("puts a finished game behind every open one", () => {
    const around = league(4);
    const done = { first: side(9, 100, 0), second: side(10, 99.9, 0) };
    const cards = cardsOf({ ...around, games: [done, ...around.games] });
    expect(closest(cards)?.[0].teamId).toBe("3");
    expect(closest(cardsOf({ ...around, games: [done] }))?.[0].teamId).toBe("9");
  });

  it("finds the closest by score where there are no chances", () => {
    const around = league(2, {
      games: [
        { first: side(1, 80, 2), second: side(2, 50, 2) },
        { first: side(3, 60, 2), second: side(4, 61, 2) },
      ],
    });
    expect(closest(cardsOf(around))?.[0].teamId).toBe("3");
  });

  it("gives a guillotine league a card a team, none of them larger", () => {
    const cards = cardsOf(league(0, { ranked: [side(1, 90, 1), side(2, 80, 0)] }));
    expect(cards.map((card) => card.length)).toEqual([1, 1]);
    expect(closest(cards)).toBeNull();
  });

  it("adds a team that only the ranking has, and no team twice", () => {
    const cards = cardsOf(league(2, { ranked: [side(1, 40, 3), side(7, 12, 1)] }));
    expect(cards.map((card) => card.map((team) => team.teamId))).toEqual([["1", "2"], ["7"]]);
  });

  it("names the three best scores, and none before kickoff", () => {
    expect(bestOf(league(8)).map((team) => team.points)).toEqual([43, 42, 41]);
    const early = league(2, { games: [{ first: side(1, null, null), second: side(2, 0, 9) }] });
    expect(bestOf(early)).toEqual([]);
  });

  it("knows when the last game is over", () => {
    expect(allOver(league(4))).toBe(false);
    expect(allOver(league(2, { games: [{ first: side(1, 9, 0), second: side(2, 8, 0) }] }))).toBe(
      true,
    );
    expect(allOver(league(0))).toBe(false);
  });
});

describe("how often it reads", () => {
  it("reads every half minute while scores move, then at the usual pace", () => {
    const answer = lineup(league(4));
    expect(sundayPace(answer, "sleeper", NOW, NOW - 60_000)).toBe(LIVE_MS);
    expect(sundayPace(answer, "sleeper", NOW, NOW - MOVING_MS)).toBeNull();
    // Yahoo allows few calls, and ESPN's numbers stand still between visits to it.
    expect(sundayPace(answer, "yahoo", NOW, NOW)).toBeNull();
    expect(sundayPace(answer, "espn", NOW, NOW)).toBeNull();
  });

  it("all but stops once every game is over", () => {
    const over = league(2, { games: [{ first: side(1, 9, 0), second: side(2, 8, 0) }] });
    expect(sundayPace(lineup(over), "sleeper", NOW, NOW)).toBe(OVER_MS);
  });

  it("tells a moved score from the same ones", () => {
    const answer = lineup(league(4));
    expect(pointsOf(answer)).toBe(pointsOf(lineup(league(4))));
    expect(pointsOf(answer)).not.toBe(pointsOf(lineup(league(6))));
    expect(pointsOf(lineup(undefined))).toBe("");
  });
});

const board = (around: AroundOut, age: string | null = null) =>
  render(<Board around={around} now={() => NOW} age={age} back={<a href="../league/">Back</a>} />)
    .container as HTMLElement;

const window720 = (width = 1280, height = 720): void => {
  vi.stubGlobal("innerWidth", width);
  vi.stubGlobal("innerHeight", height);
};

describe("the screen", () => {
  it("draws every team with points, players left and the chance", () => {
    window720();
    const page = board(league(8));
    for (let team = 1; team <= 8; team += 1) expect(screen.getByText(`Team ${team}`)).toBeTruthy();
    expect(page.querySelectorAll(".osu-card")).toHaveLength(4);
    expect(page.querySelector(".osu-lead")?.textContent).toContain("43.0");
    expect(page.textContent).toContain("3 left");
    expect(screen.getAllByRole("img", { name: /^Chance that / })).toHaveLength(4);
  });

  it("is drawn at 720 tall and grown to fit the window", () => {
    window720(1920, 1080);
    const stage = board(league(4)).querySelector<HTMLElement>(".osu-stage");
    expect(stage?.style.width).toBe("1280px");
    expect(stage?.style.height).toBe("720px");
    expect(stage?.style.transform).toContain("scale(1.5)");
  });

  it("is a plain list on a phone, and says a big screen is better", () => {
    window720(390, 800);
    const page = board(league(4));
    expect(page.querySelector<HTMLElement>(".osu-stage")?.getAttribute("style")).toBeNull();
    expect(screen.getByText("Better on a big screen.")).toBeTruthy();
    expect(screen.queryByText("Fill the screen")).toBeNull();
  });

  // Your game first on a phone (#2579), and nowhere else in the list.
  it.each(["1", "3"])("lists the game of team %s, yours, once on a phone", (mine) => {
    window720(390, 800);
    const around = league(6);
    const page = render(
      <Board around={around} mine={mine} now={() => NOW} age={null} back={null} />,
    ).container;
    const cards = page.querySelectorAll(".osu-card");
    expect(cards).toHaveLength(3);
    expect(cards[0]?.textContent).toContain(`Team ${mine}`);
    expect(screen.getAllByText(`Team ${mine}`)).toHaveLength(1);
  });

  it("shows forecasts alone before kickoff", () => {
    window720();
    const page = board(
      league(2, {
        before: true,
        games: [{ first: side(1, null, null, 0.6), second: side(2, null, null, 0.4) }],
      }),
    );
    expect(screen.getByRole("heading").textContent).toBe("This week's games");
    expect(page.textContent).toContain("60%");
    expect(page.textContent).not.toContain("Highest score");
    expect(page.textContent).not.toContain("left");
  });

  it("says who has no game, and how old the scores are", () => {
    window720();
    const page = board(league(4, { idle: ["Bye One"] }), "No connection. Scores from 3:00 PM.");
    expect(page.textContent).toContain("No game this week: Bye One.");
    expect(page.textContent).toContain("Scores from 3:00 PM");
  });

  it("runs through the best scores", () => {
    vi.useFakeTimers();
    window720();
    board(league(8));
    expect(screen.getByText("Highest score: Team 7, 43.0")).toBeTruthy();
    void act(() => void vi.advanceTimersByTime(BEST_MS));
    expect(screen.getByText("Second highest: Team 5, 42.0")).toBeTruthy();
  });

  it("keeps to the best score where less motion is wanted", () => {
    vi.useFakeTimers();
    window720();
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    board(league(8));
    void act(() => void vi.advanceTimersByTime(BEST_MS));
    expect(screen.getByText("Highest score: Team 7, 43.0")).toBeTruthy();
  });

  it("turns the page of a large league", () => {
    vi.useFakeTimers();
    window720();
    const page = board(league(20));
    expect(screen.getByText("Games 1 of 2")).toBeTruthy();
    expect(page.querySelectorAll(".osu-card")).toHaveLength(6);
    void act(() => void vi.advanceTimersByTime(TURN_MS));
    expect(screen.getByText("Games 2 of 2")).toBeTruthy();
    expect(page.querySelectorAll(".osu-card")).toHaveLength(5);
  });

  it("puts the buttons away after a minute, and moves the picture", () => {
    vi.useFakeTimers();
    window720();
    const page = board(league(4));
    const buttons = page.querySelector<HTMLElement>(".osu-buttons");
    const stage = page.querySelector<HTMLElement>(".osu-stage");
    expect(buttons?.hidden).toBe(false);
    void act(() => void vi.advanceTimersByTime(HIDE_MS));
    expect(buttons?.hidden).toBe(true);
    void act(() => void fireEvent.pointerMove(window));
    expect(buttons?.hidden).toBe(false);
    void act(() => void vi.advanceTimersByTime(SHIFT_MS));
    expect(stage?.style.transform).toContain("translate(4px, 3px)");
  });

  it("fills the screen and leaves it", () => {
    window720();
    const ask = vi.fn(() => Promise.resolve());
    Object.defineProperty(document.documentElement, "requestFullscreen", {
      value: ask,
      configurable: true,
    });
    board(league(4));
    fireEvent.click(screen.getByText("Fill the screen"));
    expect(ask).toHaveBeenCalled();
    delete (document.documentElement as { requestFullscreen?: unknown }).requestFullscreen;
  });
});

function Count({ value }: { readonly value: number }) {
  return <p>{useCounting(value)?.toFixed(1)}</p>;
}

describe("a changed score", () => {
  it("counts up to the new number", () => {
    vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"] });
    const view = render(<Count value={10} />);
    void act(() => view.rerender(<Count value={20} />));
    void act(() => void vi.advanceTimersByTime(COUNT_MS / 2));
    const half = Number(view.container.textContent);
    expect(half).toBeGreaterThan(10);
    expect(half).toBeLessThan(20);
    void act(() => void vi.advanceTimersByTime(COUNT_MS));
    expect(view.container.textContent).toBe("20.0");
  });

  it("is there at once where less motion is wanted", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const view = render(<Count value={10} />);
    void act(() => view.rerender(<Count value={20} />));
    expect(view.container.textContent).toBe("20.0");
  });
});

const json = (status: number, body: unknown) => ({ status, json: () => Promise.resolve(body) });

function app(answer: () => Promise<{ status: number; json: () => Promise<unknown> }>) {
  localStorage.setItem(
    "ontheclock.league.v1",
    JSON.stringify({ leagueId: "123456789012345678", username: "someone" }),
  );
  const fetch = vi.fn((url: string) =>
    url.includes("/lineup") ? answer() : Promise.resolve(json(404, {})),
  );
  render(<SundayApp serverUrl="https://example.test" storage={localStorage} fetch={fetch} />);
  return fetch;
}

const settle = () => act(async () => void (await vi.advanceTimersByTimeAsync(10)));

describe("the page", () => {
  it("asks for a league where none was chosen, and reads nothing", () => {
    const fetch = vi.fn();
    render(<SundayApp serverUrl="https://example.test" storage={localStorage} fetch={fetch} />);
    expect(screen.getByText("Choose your league first")).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("shows the league from one read of the lineup, with no advice of mine", async () => {
    vi.useFakeTimers();
    window720();
    const fetch = app(() => Promise.resolve(json(200, lineup(league(12)))));
    await settle();
    expect(screen.getByText("Team 12")).toBeTruthy();
    const asked = fetch.mock.calls.filter(([url]) => url.includes("/lineup"));
    expect(asked).toHaveLength(1);
    expect(document.body.textContent).not.toMatch(/start|bench|waiver|claim|swap|\(you\)/i);
    expect(document.querySelector("[data-mine]")).toBeNull();
  });

  it("keeps the last scores through ten minutes without a connection, then catches up", async () => {
    vi.useFakeTimers();
    window720();
    let down = false;
    let answer = league(4);
    app(() =>
      down ? Promise.reject(new TypeError("offline")) : Promise.resolve(json(200, lineup(answer))),
    );
    await settle();
    down = true;
    await act(async () => void (await vi.advanceTimersByTimeAsync(10 * 60_000)));
    expect(screen.getByText("Team 4")).toBeTruthy();
    expect(screen.getByText(/^No connection\. Scores from /)).toBeTruthy();
    down = false;
    answer = league(6);
    await act(async () => void (await vi.advanceTimersByTimeAsync(10 * 60_000)));
    expect(screen.getByText("Team 6")).toBeTruthy();
    expect(screen.queryByText(/^No connection/)).toBeNull();
  });

  it("says when there is nothing to show this week", async () => {
    vi.useFakeTimers();
    app(() => Promise.resolve(json(200, lineup(undefined))));
    await settle();
    expect(screen.getByText("No scores yet")).toBeTruthy();
  });

  it("sends a signed-out person to the League page", async () => {
    vi.useFakeTimers();
    app(() => Promise.resolve(json(401, {})));
    await settle();
    expect(screen.getByText("Sign in to see your league")).toBeTruthy();
  });

  it("offers another try where the first read fails", async () => {
    vi.useFakeTimers();
    app(() => Promise.reject(new TypeError("offline")));
    await settle();
    expect(screen.getByRole("button", { name: /try again/i })).toBeTruthy();
  });
});

describe("the way there", () => {
  it("is linked from Around the league", () => {
    render(<AroundLeague around={league(4)} mine="1" now={NOW} />);
    expect(screen.getByText("Put these games on a TV").getAttribute("href")).toBe("../sunday/");
  });
});

describe("outside the season", () => {
  it("says the season is over in the server's words, not that games are coming", async () => {
    vi.useFakeTimers();
    const over = "This league's season ended after week 17. The pages under More still work.";
    app(() => Promise.resolve(json(409, { detail: over })));
    await settle();
    expect(screen.getByText(over)).toBeTruthy();
    expect(screen.queryByText(/no games to show for this week yet/)).toBeNull();
  });

  it("says an ESPN league not yet drafted starts with week 1, not that it wasn't read", async () => {
    localStorage.setItem("ontheclock.league.platform.v1", "espn");
    localStorage.setItem("ontheclock.league.espn.v1", "4242");
    const fetch = vi.fn((url: string) =>
      Promise.resolve(
        url.includes("/practice/espn-leagues")
          ? json(200, [{ leagueId: "4242", teams: 12, slots: {}, drafted: false }])
          : url.endsWith("/api/v1/espn/leagues")
            ? json(200, { leagues: [] })
            : json(404, {}),
      ),
    );
    render(<SundayApp serverUrl="https://example.test" storage={localStorage} fetch={fetch} />);
    expect(await screen.findByText(/starts with week 1/)).toBeTruthy();
  });
});

describe("an ESPN league the server has not read", () => {
  const shown = (status: number): void => {
    localStorage.setItem("ontheclock.league.platform.v1", "espn");
    localStorage.setItem("ontheclock.league.espn.v1", "4242");
    const fetch = vi.fn(() => Promise.resolve(json(status, {})));
    render(<SundayApp serverUrl="https://example.test" storage={localStorage} fetch={fetch} />);
  };

  it("says how to get it here, with no Try again", async () => {
    shown(404);
    expect(await screen.findByText("We haven't read this league yet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Get the extension" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("keeps Try again when the server is down", async () => {
    shown(503);
    expect(await screen.findByRole("button", { name: "Try again" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Get the extension" })).toBeNull();
  });
});
