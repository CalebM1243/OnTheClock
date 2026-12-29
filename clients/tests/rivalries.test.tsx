import { openTab } from "./more-tabs";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PairOut, RivalriesOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import {
  loadRivalries,
  looksLikeRivalries,
  saveChoice,
  type LeagueFetch,
} from "../src/league/load";
import { Rivalries, gameSides } from "../src/league/Rivalries";
import { meetingMarks } from "../src/league/OneRival";
import { extremes, overall, recordText, streakText, versus } from "../src/league/rivalry";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";

function pair(a: number, b: number, winsA: number, winsB: number, ties = 0, streak = 0): PairOut {
  return {
    teamA: a,
    teamB: b,
    winsA,
    winsB,
    ties,
    streak,
    pointsA: winsA * 100,
    pointsB: winsB * 100,
  };
}

const DATA: RivalriesOut = {
  teams: [1, 2, 3],
  pairs: [pair(1, 2, 4, 1, 0, 3), pair(1, 3, 1, 3, 1, -2), pair(2, 3, 2, 0)],
  closest: [{ season: 2025, week: 4, teamA: 1, teamB: 2, pointsA: 99, pointsB: 99.5, margin: 0.5 }],
  blowouts: [{ season: 2026, week: 2, teamA: 3, teamB: 1, pointsA: 150, pointsB: 60, margin: 90 }],
  games: 14,
  seasons: 2,
  leftOut: 3,
  myTeam: null,
  teamNames: {},
  readAt: null,
};

const NAMED: RivalriesOut = {
  ...DATA,
  teamNames: { "1": "Little Lambs", "3": "<img src=x onerror=alert(1)> 🏈" },
};

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

/** A game in one line, winner first, from its two sides. */
const gameText = (...args: Parameters<typeof gameSides>): string =>
  gameSides(...args)
    .map((side) => `${side.name} ${side.points}`)
    .join(", ");

/** The words under a small heading: "Nemesis Bench Warmers 0-3 your record". */
const highlight = (kicker: string): string =>
  screen.getByText(kicker).closest(".otl-half-team")?.textContent ?? "";

describe("versus", () => {
  it("reads a pair from either side", () => {
    const one = versus(DATA.pairs, 1);
    expect(one.map((r) => [r.opponent, r.wins, r.losses, r.ties])).toEqual([
      [2, 4, 1, 0],
      [3, 1, 3, 1],
    ]);
    const three = versus(DATA.pairs, 3);
    expect(three.find((r) => r.opponent === 1)).toMatchObject({ wins: 3, losses: 1, ties: 1 });
    expect(three.find((r) => r.opponent === 1)?.pointsFor).toBe(300);
  });

  it("skips pairs with no games and other teams' pairs", () => {
    expect(versus([pair(1, 2, 0, 0), pair(2, 3, 1, 0)], 1)).toEqual([]);
  });

  it("names a nemesis and a victim only from enough games and a real edge", () => {
    const { nemesis, victim } = extremes(versus(DATA.pairs, 1));
    expect(nemesis?.opponent).toBe(3);
    expect(victim?.opponent).toBe(2);
    expect(extremes(versus([pair(1, 2, 1, 0)], 1))).toEqual({ nemesis: null, victim: null });
    expect(extremes(versus([pair(1, 2, 2, 2)], 1))).toEqual({ nemesis: null, victim: null });
  });

  it("adds up the record against everyone", () => {
    expect(overall(versus(DATA.pairs, 1))).toEqual({ wins: 5, losses: 4, ties: 1 });
    expect(overall([])).toEqual({ wins: 0, losses: 0, ties: 0 });
  });

  it("writes records", () => {
    expect(recordText({ wins: 5, losses: 2, ties: 0 })).toBe("5-2");
    expect(recordText({ wins: 5, losses: 2, ties: 1 })).toBe("5-2-1");
  });

  it("reads the streak from the picked team's side", () => {
    expect(versus(DATA.pairs, 1).map((r) => r.streak)).toEqual([3, -2]);
    expect(versus(DATA.pairs, 3).find((r) => r.opponent === 1)?.streak).toBe(2);
    expect(streakText(3)).toBe("W3");
    expect(streakText(-1)).toBe("L1");
    expect(streakText(0)).toBe("-");
  });

  it("writes a game with the winner first", () => {
    expect(gameText(DATA.blowouts[0] as never)).toBe("Team 3 150.0, Team 1 60.0");
  });

  it("uses the names managers gave their teams, and Team N for the rest", () => {
    expect(gameText(DATA.blowouts[0] as never, { "1": "Little Lambs" })).toBe(
      "Team 3 150.0, Little Lambs 60.0",
    );
    expect(gameText(DATA.blowouts[0] as never, { "1": "   " })).toBe("Team 3 150.0, Team 1 60.0");
  });

  it("marks the person's own team in a game", () => {
    expect(gameText(DATA.blowouts[0] as never, { "1": "Little Lambs" }, 1)).toBe(
      "Team 3 150.0, Little Lambs (you) 60.0",
    );
    expect(gameText(DATA.blowouts[0] as never, undefined, 3)).toBe(
      "Team 3 (you) 150.0, Team 1 60.0",
    );
  });
});

describe("loadRivalries", () => {
  it("asks the right route for each platform, with the key", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url, init) => {
      urls.push(`${url} ${init.headers.Authorization}`);
      return Promise.resolve(answer(200, DATA));
    };
    const base = "https://example.test";
    expect((await loadRivalries(fetch, base, TOKEN, "sleeper", LEAGUE)).kind).toBe("ok");
    expect((await loadRivalries(fetch, base, TOKEN, "espn", "555")).kind).toBe("ok");
    expect(urls).toEqual([
      `${base}/api/v1/sleeper/leagues/${LEAGUE}/rivalries Bearer ${TOKEN}`,
      `${base}/api/v1/espn/leagues/555/rivalries Bearer ${TOKEN}`,
    ]);
  });

  it("turns each failure into a message", async () => {
    const run = (status: number, body: unknown = {}) =>
      loadRivalries(
        () => Promise.resolve(answer(status, body)),
        "https://example.test",
        TOKEN,
        "espn",
        "5",
      );
    expect(await run(401)).toMatchObject({ kind: "needs-key" });
    expect(await run(404)).toMatchObject({ kind: "problem" });
    expect(await run(409)).toMatchObject({
      kind: "problem",
      message: expect.stringMatching(/played/),
    });
    expect(await run(200, { nope: 1 })).toMatchObject({ kind: "problem" });
    expect(await run(500)).toMatchObject({ kind: "problem" });
    const down = await loadRivalries(
      () => Promise.reject(new Error("x")),
      "https://example.test",
      TOKEN,
      "sleeper",
      LEAGUE,
    );
    expect(down.kind).toBe("problem");
  });

  it("recognizes the server's shape", () => {
    expect(looksLikeRivalries(DATA)).toBe(true);
    expect(looksLikeRivalries(null)).toBe(false);
    expect(looksLikeRivalries({ ...DATA, pairs: "x" })).toBe(false);
  });
});

describe("the Rivalries tab", () => {
  const props = (store: Store, fetch: LeagueFetch) => ({
    serverUrl: "https://example.test",
    fetch,
    token: TOKEN,
    platform: "sleeper" as const,
    leagueId: LEAGUE,
    storage: store,
  });

  it("calls nobody you until a team is picked, then shows its records and remembers it", async () => {
    const store = new Store();
    render(<Rivalries {...props(store, () => Promise.resolve(answer(200, DATA)))} />);
    await waitFor(() => expect(screen.getByRole("heading", { name: "Your record" })).toBeTruthy());
    expect(screen.getByText(/Pick your team above/)).toBeTruthy();
    expect(screen.queryByText("Nemesis")).toBeNull();
    expect(document.body.textContent).not.toContain("(you)");
    expect(screen.getByText(/3 games with managers/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Team"), { target: { value: "1" } });
    await waitFor(() => expect(highlight("Nemesis")).toMatch(/Team 3.*1-3-1/));
    fireEvent.change(screen.getByLabelText("Team"), { target: { value: "3" } });
    await waitFor(() => expect(screen.getByText("Favorite victim")).toBeTruthy());
    expect(store.getItem("ontheclock.league.rivalry-team.v1")).toBe(
      JSON.stringify({ [LEAGUE]: 3 }),
    );
    expect(screen.getByText("Closest games")).toBeTruthy();
    expect(screen.getByText("Biggest blowouts")).toBeTruthy();
  });

  it("shows team names in the picker, the table, the highlights and the game lists", async () => {
    const store = new Store();
    store.setItem("ontheclock.league.rivalry-team.v1", JSON.stringify({ [LEAGUE]: 2 }));
    const { container } = render(
      <Rivalries {...props(store, () => Promise.resolve(answer(200, NAMED)))} />,
    );
    const select = await screen.findByLabelText<HTMLSelectElement>("Team");
    expect([...select.options].map((o) => o.text)).toEqual([
      "Little Lambs",
      "Team 2",
      "<img src=x onerror=alert(1)> 🏈",
    ]);
    expect(highlight("Nemesis")).toMatch(/Little Lambs.*1-4/);
    expect(highlight("Favorite victim")).toContain("<img src=x onerror=alert(1)> 🏈");
    expect(highlight("Favorite victim")).toContain("2-0");
    expect(container.textContent).toContain("Little Lambs");
    // Closest game: team 1 against team 2 (the picked team is "(you)").
    expect(container.textContent).toMatch(/Team 2 \(you\)\s*99\.5\s*Little Lambs\s*99\.0/);
    expect(container.querySelector("img")).toBeNull(); // names are text, never markup
  });

  it("opens an answer that has no names at all", async () => {
    const old = JSON.parse(JSON.stringify(DATA)) as Record<string, unknown>;
    delete old.teamNames;
    const store = new Store();
    store.setItem("ontheclock.league.rivalry-team.v1", JSON.stringify({ [LEAGUE]: 1 }));
    render(<Rivalries {...props(store, () => Promise.resolve(answer(200, old)))} />);
    expect(await screen.findByRole("heading", { name: "Your record" })).toBeTruthy();
    expect(highlight("Nemesis")).toMatch(/Team 3.*1-3-1/);
  });

  it("starts on the person's own team when ESPN told us which it is", async () => {
    const store = new Store();
    store.setItem("ontheclock.league.rivalry-team.v1", JSON.stringify({ [LEAGUE]: 1 }));
    const mine = { ...DATA, myTeam: 3 };
    render(<Rivalries {...props(store, () => Promise.resolve(answer(200, mine)))} />);
    const select = await screen.findByLabelText<HTMLSelectElement>("Team");
    expect(select.value).toBe("3");
    expect(screen.getByRole("heading", { name: "Your record" })).toBeTruthy();
    // Another team's figures are never called yours.
    fireEvent.change(select, { target: { value: "1" } });
    expect(screen.getByRole("heading", { name: "Team 1's record" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Everyone they have played" })).toBeTruthy();
    expect(screen.queryByText("your record")).toBeNull();
    expect(screen.queryByText("Team 1 (you)")).toBeNull();
  });

  it("doesn't use the team picked in one league as yours in another", async () => {
    const store = new Store();
    const view = (leagueId: string) =>
      render(
        <Rivalries
          {...props(store, () => Promise.resolve(answer(200, DATA)))}
          leagueId={leagueId}
        />,
      );
    view(LEAGUE);
    fireEvent.change(await screen.findByLabelText("Team"), { target: { value: "3" } });
    cleanup();
    view("1290208371531350017");
    const other = await screen.findByLabelText<HTMLSelectElement>("Team");
    expect(other.value).toBe("");
  });

  it("asks the server with the username this league was chosen with", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    const asked: string[] = [];
    render(
      <Rivalries
        {...props(store, (url) => {
          asked.push(url);
          return Promise.resolve(answer(200, DATA));
        })}
      />,
    );
    await screen.findByLabelText("Team");
    expect(asked[0]).toContain("/rivalries?user=someone");
  });

  it("offers a retry after a problem", async () => {
    let calls = 0;
    const fetch: LeagueFetch = () => {
      calls += 1;
      return Promise.resolve(calls === 1 ? answer(500) : answer(200, DATA));
    };
    render(<Rivalries {...props(new Store(), fetch)} />);
    fireEvent.click(await screen.findByText("Try again"));
    await waitFor(() => expect(screen.getByText("Closest games")).toBeTruthy());
  });

  it("asks for the key when the server wants one", async () => {
    render(<Rivalries {...props(new Store(), () => Promise.resolve(answer(401)))} />);
    expect(await screen.findByRole("alert")).toBeTruthy();
  });

  it("is a tab of the League page", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "someone" });
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve(answer(200, DATA));
    };
    render(
      <LeagueApp serverUrl="https://example.test" storage={store} fetch={fetch} now={() => 0} />,
    );
    await openTab("Rivalries");
    await waitFor(() => expect(screen.getByText("Biggest blowouts")).toBeTruthy());
    expect(urls.some((u) => u.includes(`/sleeper/leagues/${LEAGUE}/rivalries?user=`))).toBe(true);
  });
});

describe("one rival opened", () => {
  const MEETINGS = {
    games: [
      { season: 2026, week: 9, points: 120, rivalPoints: 80 },
      { season: 2026, week: 4, points: 90, rivalPoints: 91 },
      { season: 2025, week: 4, points: 101, rivalPoints: 100 },
      { season: 2025, week: 1, points: 70, rivalPoints: 130 },
    ],
    seasons: 2,
  };

  function show(games: unknown = MEETINGS, status = 200) {
    const asked: string[] = [];
    const fetchFn: LeagueFetch = (url) => {
      asked.push(url);
      return Promise.resolve(
        url.includes("/games") ? answer(status, games) : answer(200, { ...NAMED, myTeam: 1 }),
      );
    };
    render(
      <Rivalries
        serverUrl="https://otc.example"
        fetch={fetchFn}
        token={TOKEN}
        platform="sleeper"
        leagueId={LEAGUE}
        storage={new Store()}
      />,
    );
    return asked;
  }

  const row = async (name: RegExp) => screen.findByRole("button", { name });

  it("shows every game on a tap, with the biggest wins and the closest marked", async () => {
    const asked = show();
    const bench = await row(/^Team 2 /);
    expect(bench.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(bench);
    await screen.findByText(/2026, week 9/);
    expect(asked.at(-1)).toBe(
      `https://otc.example/api/v1/sleeper/leagues/${LEAGUE}/rivalries/1/games?with=2`,
    );
    expect(screen.getByText("2026, week 9 · Your biggest win")).toBeTruthy();
    expect(screen.getByText("2025, week 1 · Team 2's biggest win")).toBeTruthy();
    expect(screen.getByText("2026, week 4 · Closest game")).toBeTruthy();
    expect(screen.getByText("2025, week 4")).toBeTruthy();
    expect(screen.getByText(/from 2 seasons read/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Share this rivalry" })).toBeTruthy();
    fireEvent.click(bench);
    expect(screen.queryByText(/2026, week 9/)).toBeNull();
  });

  it("says when the games can't be read, and asks again", async () => {
    const asked = show({}, 500);
    fireEvent.click(await row(/^Team 2 /));
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(asked.filter((u) => u.includes("/games"))).toHaveLength(2));
  });

  it("marks nothing for a single meeting", () => {
    expect(meetingMarks(MEETINGS.games.slice(0, 1), "mine", "theirs")).toEqual([""]);
    expect(meetingMarks([], "mine", "theirs")).toEqual([]);
  });
});
