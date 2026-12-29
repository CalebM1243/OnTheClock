// Defenses and kickers for the next four weeks (issue #2204).
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { StreamerCell, StreamerRow, StreamersAnswer } from "../src/core/api.gen";

import { rememberEspnLeagues, type ListedEspnLeague } from "../src/league/load";
import { holderWords, matchup, shadesOf, sorted, whyNotFirst, worth } from "../src/streamers/grid";
import { streamersPath } from "../src/streamers/load";
import { StreamersApp } from "../src/streamers/StreamersApp";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const cell = (week: number, points: number | null, bye = false): StreamerCell => ({
  week,
  points,
  bye,
  opponent: bye ? null : "NYJ",
  home: true,
});

const row = (team: string, points: readonly (number | null)[], change = {}): StreamerRow => ({
  team,
  name: `${team} defense`,
  opponentTotal: 20,
  started: false,
  holder: null,
  holderName: null,
  cells: points.map((p, at) => cell(11 + at, p)),
  ...change,
});

const ROWS = [row("KC", [9, 4]), row("BUF", [8, 10]), row("NYJ", [null, 7])];
const ANSWER: StreamersAnswer = {
  week: 11,
  weeks: [11, 12],
  rows: ROWS,
  scoring: "standard",
  spots: ["DEF", "K"],
  projectionsRead: true,
  linesAt: null,
};

describe("the grid's sums", () => {
  it("sorts by one week, or by two together, numbers missing last", () => {
    const teams = (order: number | "two") => sorted(ROWS, order).map((r) => r.team);
    expect(teams(0)).toEqual(["KC", "BUF", "NYJ"]);
    expect(teams(1)).toEqual(["BUF", "NYJ", "KC"]);
    expect(teams("two")).toEqual(["BUF", "KC", "NYJ"]);
  });

  it("counts a bye as nothing in two weeks together", () => {
    const bye = { ...row("MIA", []), cells: [cell(11, 6), cell(12, null, true)] };
    expect(worth(bye, "two")).toBe(6);
    expect(worth(row("NYJ", [null, 7]), "two")).toBeNull();
    expect(worth(row("NYJ", [1]), 3)).toBeNull();
  });

  it("is darker where the points are higher", () => {
    const shade = shadesOf(ROWS);
    expect([shade(4), shade(7), shade(10), shade(null)]).toEqual([0, 2, 4, 0]);
    expect(shadesOf([])(null)).toBe(0);
  });

  it("words a matchup and a holder", () => {
    expect(matchup(cell(11, 1))).toBe("vs NYJ");
    expect(matchup({ ...cell(11, 1), home: false })).toBe("at NYJ");
    expect(matchup(cell(11, null, true))).toBe("Bye");
    expect(matchup({ ...cell(11, 1), opponent: null })).toBe("");
    expect(holderWords(row("KC", []))).toBeNull();
    expect(holderWords(row("KC", [], { holder: "taken", holderName: "Rivals" }))).toBe("Rivals");
    expect(holderWords(row("KC", [], { holder: "taken" }))).toBe("Taken");
    expect(holderWords(row("KC", [], { holder: "yours" }))).toBe("Yours");
    expect(holderWords(row("KC", [], { holder: "free" }))).toBe("Free");
  });

  it("says why the first isn't the one to add", () => {
    const free = row("BUF", [8], { holder: "free" });
    const first = (change: object) => whyNotFirst([row("KC", [9], change), free]);
    expect(first({ holder: "taken" })).toBe(
      "KC defense is first but is taken in your league. The best you can still add is BUF defense.",
    );
    expect(first({ holder: "yours" })).toContain("already yours");
    expect(first({ holder: "free", started: true })).toContain("already played");
    expect(first({ holder: "free" })).toBeNull();
    expect(first({})).toBeNull();
    expect(whyNotFirst([row("KC", [9], { holder: "taken" })])).toBeNull();
  });

  it("asks for the chosen league, or for the clubs alone", () => {
    expect(streamersPath(localStorage, "DEF")).toBe("/api/v1/streamers?position=DEF");
    localStorage.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: "123456789012345678", username: "someone" }),
    );
    expect(streamersPath(localStorage, "K")).toBe(
      "/api/v1/sleeper/leagues/123456789012345678/streamers?user=someone&position=K",
    );
    localStorage.setItem("ontheclock.league.platform.v1", "espn");
    expect(streamersPath(localStorage, "K")).toBe("/api/v1/streamers?position=K");
    localStorage.setItem("ontheclock.league.espn.v1", "4242");
    expect(streamersPath(localStorage, "K")).toBe("/api/v1/espn/leagues/4242/streamers?position=K");
    localStorage.setItem("ontheclock.league.platform.v1", "yahoo");
    expect(streamersPath(localStorage, "K")).toBe("/api/v1/streamers?position=K");
  });
});

const json = (status: number, body: unknown) => ({ status, json: () => Promise.resolve(body) });

function app(answer: (url: string) => ReturnType<typeof json>) {
  const fetch = vi.fn((url: string) => Promise.resolve(answer(url)));
  render(<StreamersApp serverUrl="https://example.test" storage={localStorage} fetch={fetch} />);
  return fetch;
}

const names = (): string[] =>
  screen.getAllByRole("rowheader").map((header) => header.textContent ?? "");

describe("the page", () => {
  it("is a table of the clubs, and sorts by the week tapped", async () => {
    app(() => json(200, ANSWER));
    await screen.findByRole("table");
    expect(names()).toEqual(["KC defense", "BUF defense", "NYJ defense"]);
    expect(document.querySelectorAll("tbody th .ont-logo")).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", { name: "Week 12" }));
    expect(names()[0]).toBe("BUF defense");
    fireEvent.click(screen.getByRole("button", { name: "Best two weeks together" }));
    expect(names()).toEqual(["BUF defense", "KC defense", "NYJ defense"]);
    expect(screen.getByText(/comes from the betting line/)).toBeTruthy();
  });

  it("names its table, and says the new order when the rows move", async () => {
    app(() => json(200, ANSWER));
    await screen.findByRole("table", { name: "Defenses by week" });
    const said = () => screen.getByRole("status").textContent;
    fireEvent.click(screen.getByRole("button", { name: "Week 12" }));
    expect(said()).toBe("3 defenses, best in week 12 first");
    fireEvent.click(screen.getByRole("button", { name: "Best two weeks together" }));
    expect(said()).toBe("3 defenses, best two weeks together");
  });

  it("asks again for kickers and says swapping them showed no gain", async () => {
    const fetch = app((url) =>
      json(200, url.includes("position=K") ? { ...ANSWER, rows: [row("KC", [7, 8])] } : ANSWER),
    );
    await screen.findByRole("table");
    fireEvent.click(screen.getByRole("button", { name: "Kickers" }));
    await waitFor(() => expect(names()).toEqual(["KC defense"]));
    expect(screen.getByText(/no gain from swapping kickers/)).toBeTruthy();
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("says when the league gives kickers nothing, not a page of zeros", async () => {
    app((url) =>
      json(200, {
        ...ANSWER,
        scoring: "league",
        rows: url.includes("position=K") ? [row("KC", [0, 0, null])] : ANSWER.rows,
      }),
    );
    await screen.findByRole("table");
    fireEvent.click(screen.getByRole("button", { name: "Kickers" }));
    expect(await screen.findByText("Your league has no points for kickers")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("leaves out the grid of a position the league doesn't start", async () => {
    app((url) =>
      url.includes("position=DEF")
        ? json(200, { ...ANSWER, rows: [], spots: ["K"] })
        : json(200, { ...ANSWER, rows: [row("KC", [7, 8])], spots: ["K"] }),
    );
    await waitFor(() => expect(names()).toEqual(["KC defense"]));
    expect(screen.queryByRole("button", { name: "Defenses" })).toBeNull();
    expect(screen.queryByRole("group", { name: "Position" })).toBeNull();
  });

  it("says so when the league starts neither", async () => {
    app(() => json(200, { ...ANSWER, rows: [], spots: [] }));
    expect(await screen.findByText("Nothing to pick up here")).toBeTruthy();
  });

  it("drops the two weeks' button in the last week", async () => {
    app(() => json(200, { ...ANSWER, weeks: [18], rows: [row("KC", [9])] }));
    const table = await screen.findByRole("table");
    expect(within(table).getAllByRole("columnheader")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Best two weeks together" })).toBeNull();
  });

  it("says when a projection couldn't be read", async () => {
    app(() => json(200, { ...ANSWER, projectionsRead: false, scoring: "league" }));
    await screen.findByText(/couldn't be read just now/);
    expect(screen.getByText("Projections use your league's scoring.")).toBeTruthy();
  });

  it("says so outside the season", async () => {
    app(() => json(200, { ...ANSWER, week: null, rows: [], weeks: [] }));
    expect(await screen.findByText("No games to show")).toBeTruthy();
  });

  it("sends a signed-out person to the League page", async () => {
    app(() => json(401, {}));
    expect(await screen.findByText("Sign in first")).toBeTruthy();
  });

  it("says a failure in our words with its number, not the server's", async () => {
    app(() => json(503, { detail: "upstream said no" }));
    expect(await screen.findByRole("button", { name: /try again/i })).toBeTruthy();
    expect(screen.getByText("Error 503")).toBeTruthy();
    expect(screen.queryByText("upstream said no")).toBeNull();
  });

  it("says a finished season plainly, with nothing to try again", async () => {
    const over = "This league's season ended after week 17. The pages under More still work.";
    app(() => json(409, { detail: over }));
    expect(await screen.findByText(over)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /try again/i })).toBeNull();
  });
});

describe("an ESPN league the server has not read", () => {
  const chosen = (): void => {
    localStorage.setItem("ontheclock.league.platform.v1", "espn");
    localStorage.setItem("ontheclock.league.espn.v1", "4242");
  };

  it("says how to get it here, with no Try again", async () => {
    chosen();
    app(() => json(404, {}));
    expect(await screen.findByText("We haven't read this league yet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Get the extension" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("never calls a league new to us over a week old, whatever was listed before", async () => {
    chosen();
    const league = { leagueId: "4242", season: 2027 } as unknown as ListedEspnLeague;
    rememberEspnLeagues(localStorage, { kind: "ok", leagues: [league] }, "");
    app(() => json(404, {}));
    expect(await screen.findByText("We haven't read this league yet")).toBeTruthy();
    expect(screen.queryByText("It's been over a week")).toBeNull();
  });

  it("says so when the read has run out", async () => {
    chosen();
    app(() => json(410, {}));
    expect(await screen.findByText("It's been over a week")).toBeTruthy();
  });

  it("keeps Try again when the server is down", async () => {
    chosen();
    app(() => json(503, {}));
    expect(await screen.findByRole("button", { name: "Try again" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Get the extension" })).toBeNull();
  });
});
