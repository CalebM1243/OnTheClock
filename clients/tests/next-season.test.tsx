import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { EarlyPicksOut, EarlyPlayer } from "../src/core/api.gen";
import { keptLeague, loadEarly, path, type EarlyFetch } from "../src/nextseason/load";
import { NextSeasonApp } from "../src/nextseason/NextSeasonApp";
import { change, day, finish, lastPick, roundOf } from "../src/nextseason/words";

afterEach(cleanup);

function player(id: string, place: number, over: Partial<EarlyPlayer> = {}): EarlyPlayer {
  return {
    playerId: id,
    name: `Player ${id}`,
    position: "RB",
    team: "DET",
    age: 24,
    place,
    averagePick: place + 0.2,
    positionPlace: 1,
    lastPlace: place + 3,
    lastAveragePick: place + 3.4,
    finish: 2,
    weekChange: null,
    ...over,
  };
}

function picks(over: Partial<EarlyPicksOut> = {}): EarlyPicksOut {
  return {
    season: "2027",
    lastSeason: "2026",
    source: "Sleeper",
    lastRead: true,
    finishFinal: false,
    since: null,
    picksFrom: "sleeper",
    boardReady: false,
    players: [
      player("a", 1),
      player("b", 13, {
        position: "WR",
        team: null,
        age: null,
        lastAveragePick: null,
        finish: null,
      }),
    ],
    risers: [player("a", 1)],
    fallers: [],
    yours: [],
    ...over,
  };
}

const LEAGUE = "800000000000000001";

function store(values: Record<string, string> = {}) {
  const held = new Map(Object.entries(values));
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
  };
}

const chosen = (kind: string) =>
  store({
    "ontheclock.league.v1": JSON.stringify({ leagueId: LEAGUE, username: "madeup" }),
    "ontheclock.league.kind.v1": JSON.stringify({ [LEAGUE]: kind }),
  });

function server(status = 200, body: unknown = picks()) {
  const urls: string[] = [];
  const fetch: EarlyFetch = (url) => {
    urls.push(url);
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  return { urls, fetch };
}

const draw = (fetch: EarlyFetch, storage = store()) =>
  render(<NextSeasonApp serverUrl="https://x.test" storage={storage} fetch={fetch} />);

describe("which league's players are marked", () => {
  it.each(["keeper", "dynasty"])("asks for a %s league's", (kind) => {
    expect(keptLeague(chosen(kind))).toEqual({ leagueId: LEAGUE, username: "madeup" });
  });

  it.each(["redraft", "guillotine"])("asks for none in a %s league", (kind) => {
    expect(keptLeague(chosen(kind))).toBeNull();
  });

  it("asks for none with no league chosen", () => {
    expect(keptLeague(store())).toBeNull();
  });

  it("names the league only when there is one", () => {
    expect(path({ scoring: "half", superflex: true }, null)).toBe(
      "/api/v1/early-picks?scoring=half&superflex=true",
    );
    expect(path({ scoring: "ppr", superflex: false }, { leagueId: "1", username: "u" })).toBe(
      "/api/v1/early-picks?scoring=ppr&superflex=false&league=1&user=u",
    );
  });
});

describe("the call", () => {
  it.each([[409, "Next season's list can't be read right now. Try again in a minute."]])(
    "says %i plainly",
    async (status, message) => {
      const got = await loadEarly(
        server(status).fetch,
        "https://x.test",
        "k",
        { scoring: "ppr", superflex: false },
        null,
      );
      expect(got).toEqual({ kind: "problem", message });
    },
  );

  it("asks for a key on 401 and won't take a half answer", async () => {
    const ask = (status: number, body?: unknown) =>
      loadEarly(
        server(status, body).fetch,
        "https://x.test",
        "k",
        { scoring: "ppr", superflex: false },
        null,
      );
    expect(await ask(401)).toEqual({ kind: "needs-key", wrongKey: true });
    expect((await ask(200, { players: [] })).kind).toBe("problem");
  });
});

describe("a row", () => {
  it("colors the position and labels the age", async () => {
    const { container } = draw(server().fetch);
    await screen.findByText("Round 1");
    const meta = container.querySelector(".otns-list .op-meta");
    expect(meta?.querySelector("[data-pos]")?.textContent).toBe("RB");
    expect(meta?.textContent).toContain("age 24");
  });
});

describe("the words", () => {
  it("says what he went for and how he finished", () => {
    expect(lastPick(player("a", 1), "2026")).toBe("2026 average pick 4.4");
    expect(lastPick(player("a", 1, { lastAveragePick: null }), "2026")).toBe("new since 2026");
    expect(finish(player("a", 1), "2026")).toBe("RB2 in 2026");
    expect(finish(player("a", 1, { finish: null }), "2026")).toBe("no games in 2026");
  });

  it("counts rounds of twelve and says a move in words", () => {
    expect([1, 12, 13, 200].map(roundOf)).toEqual([1, 1, 2, 17]);
    expect(change(3)).toEqual({ mark: "▲3", said: "up 3 places", way: "up" });
    expect(change(-1)).toEqual({ mark: "▼1", said: "down 1 place", way: "down" });
    expect(change(0).said).toBe("no change");
    expect(day("2026-12-28")).toBe("28 Dec");
  });
});

describe("the page", () => {
  it("lists the picks in rounds, with the risers, and says it will move", async () => {
    draw(server().fetch);
    expect(await screen.findByRole("heading", { name: "Round 1" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Round 2" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: /2027/ })).toBeTruthy();
    expect(screen.getByText("From early drafts on Sleeper. It will move a lot.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: /risers since last August/ })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /fallers/ })).toBeNull();
    expect(screen.getByText(/Changes from week to week show after a week/)).toBeTruthy();
    expect(screen.queryByText(/The Board has/)).toBeNull();
    expect(document.body.textContent).not.toMatch(/ADP/);
  });

  it("filters by position and keeps the round a man goes in", async () => {
    draw(server().fetch);
    await screen.findByRole("heading", { name: "Round 1" });
    const chips = screen.getByRole("group", { name: "Position" });
    fireEvent.click(within(chips).getByRole("button", { name: "WR" }));
    expect(screen.queryByRole("heading", { name: "Round 1" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Round 2" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /risers/ })).toBeNull();
    fireEvent.click(within(chips).getByRole("button", { name: "K" }));
    expect(screen.getByText(/Nobody at this position/)).toBeTruthy();
  });

  it("asks again for another scoring and for superflex", async () => {
    const { urls, fetch } = server();
    draw(fetch);
    await screen.findByRole("heading", { name: "Round 1" });
    fireEvent.click(screen.getByRole("button", { name: "Half PPR" }));
    fireEvent.click(screen.getByRole("button", { name: "Superflex" }));
    await waitFor(() => expect(urls.at(-1)).toContain("scoring=half&superflex=true"));
  });

  it("marks your players, shows moves since a date and links the Board", async () => {
    const body = picks({
      yours: ["a"],
      since: "2027-01-04",
      boardReady: true,
      players: [player("a", 1, { weekChange: 2 })],
      risers: [],
    });
    draw(server(200, body).fetch, chosen("dynasty"));
    expect(await screen.findByText("Yours")).toBeTruthy();
    expect(screen.getByText("up 2 places")).toBeTruthy();
    expect(screen.getByText(/since 4 Jan/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "The Board has 2027 points now" })).toBeTruthy();
  });

  it("says when this season couldn't be read", async () => {
    draw(server(200, picks({ lastRead: false })).fetch);
    expect(await screen.findByText(/couldn't read 2026/)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /risers/ })).toBeNull();
  });

  it("offers another try when the list can't be read", async () => {
    draw(server(503).fetch);
    expect(await screen.findByRole("button", { name: /try again/i })).toBeTruthy();
  });
});
