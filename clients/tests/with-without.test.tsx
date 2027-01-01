/** With and without a teammate (issue #2876). All players are made up. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlayerSplits, TeammateSplit, TopSplit } from "../src/core/api.gen";
import { keyOf } from "../src/milestones/yours-key";
import { Splits } from "../src/player/Splits";
import { WithWithout, NOBODY } from "../src/player/WithWithout";
import { splitCard } from "../src/with-without/card";
import { splitsPath } from "../src/with-without/load";
import { homeAway, tapOf, use } from "../src/with-without/Rows";
import { yoursFirst } from "../src/with-without/WithWithoutApp";

afterEach(cleanup);

const man = (playerId: string, name: string) => ({
  playerId,
  espnId: 900,
  name,
  position: "WR",
  team: "SEA",
});
const side = (games: number, points: number) => ({ games, points, targets: 6.5, carries: 0 });
const MATE: TeammateSplit = {
  player: man("2", "Alex Example"),
  withHim: side(4, 10.5),
  withoutHim: side(2, 30.1),
  weeksWith: [1],
  weeksWithout: [2],
};
const game = (week: number, points: number, leftEarly = false) => ({
  week,
  points,
  targets: 5,
  carries: 0,
  snaps: 80,
  home: week === 1,
  opponent: "KC",
  leftEarly,
});
const FOUND: PlayerSplits = {
  player: man("1", "Sam Sample"),
  games: [game(1, 10.5), game(2, 30.1, true), game(18, 3)],
  teammates: [MATE],
  home: side(1, 10.5),
  away: side(1, 30.1),
  closed: null,
};

const storage = { getItem: () => null };

function fetching(body: unknown) {
  return vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status: 200 })));
}

const place = (fetch: ReturnType<typeof fetching>, leagueId = "") => ({
  fetch,
  serverUrl: "https://example.test",
  token: "t",
  platform: "espn" as const,
  storage,
  leagueId,
});

describe("with and without", () => {
  it("shows both averages with their counts, the games and home against away", async () => {
    render(<WithWithout at={place(fetching(FOUND), "12")} playerId="1" />);
    await waitFor(() => screen.getByText("10.5 · 4 games"));
    expect(screen.getByText("30.1 · 2 games")).toBeTruthy();
    expect(screen.getByText("At home 10.5 (1 game), away 30.1 (1 game)")).toBeTruthy();
    expect(screen.getByText("Without, left early")).toBeTruthy();
    expect(screen.getByText("not averaged")).toBeTruthy();
  });

  it("says so when no teammate counts, and offers another try after a fault", async () => {
    render(<WithWithout at={place(fetching({ ...FOUND, teammates: [] }))} playerId="1" />);
    await waitFor(() => screen.getByText(NOBODY));
    cleanup();
    const failing = vi.fn(() => Promise.resolve(new Response("", { status: 500 })));
    render(<WithWithout at={place(failing)} playerId="1" />);
    await waitFor(() => screen.getByRole("button", { name: "Try again" }));
  });

  it("isn't fetched until the fold is opened", async () => {
    const fetch = fetching(FOUND);
    const view = { playerId: "1", season: { games: 3 }, ahead: null } as never;
    const at = { ...place(fetch), player: { position: "WR" } };
    const { container } = render(<Splits at={at} view={view} />);
    expect(screen.getByText("With and without")).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
    const fold = container.querySelector("details") as HTMLDetailsElement;
    fold.open = true;
    fireEvent(fold, new Event("toggle"));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
  });

  it.each([
    ["a kicker", "K", { games: 3 }],
    ["a defense", "DEF", { games: 3 }],
    ["one who hasn't played", "WR", null],
  ])("has no fold for %s", (_, position, season) => {
    const view = { playerId: "1", season, ahead: null } as never;
    const at = { ...place(fetching(FOUND)), player: { position } };
    expect(render(<Splits at={at} view={view} />).container.childElementCount).toBe(0);
  });

  it("asks in the league's scoring, or with the settings without a league", () => {
    expect(splitsPath(place(fetching(FOUND), "12"), "7")).toBe(
      "/api/v1/espn/leagues/12/players/7/splits",
    );
    expect(splitsPath(place(fetching(FOUND)), "7")).toMatch(
      /^\/api\/v1\/players\/7\/splits\?scoring=\w+&passTd=4&tePremium=0$/,
    );
  });

  it("puts the person's players first", () => {
    const rows = ["Sam Sample", "Alex Example"].map((name, i): TopSplit => ({
      player: man(String(i), name),
      teammate: MATE,
    }));
    const yours = { keys: new Set([keyOf({ name: "Alex Example", team: "SEA" })]) };
    expect(yoursFirst(rows, null)).toEqual(rows);
    expect(yoursFirst(rows, yours)[0]?.player.name).toBe("Alex Example");
  });

  it("words targets, carries and ESPN's ids", () => {
    expect(use({ games: 1, points: 1, targets: 1, carries: 2 })).toBe("1 target, 2 carries a game");
    expect(use({ games: 1, points: 1, targets: 0, carries: 0 })).toBe("");
    expect(homeAway({ ...FOUND, home: null })).toBe("Away 30.1 (1 game)");
    expect(tapOf(man("1", "Sam Sample"), "espn").playerId).toBe("900");
  });

  it("draws a card with both counts", () => {
    const card = splitCard({
      player: "Sam Sample",
      teammate: "Alex Example",
      withHim: side(4, 10.5),
      withoutHim: side(2, 30.1),
    });
    expect(card.alt).toContain("10.5 points a game, 4 games");
    expect(card.alt).toContain("30.1 points a game, 2 games");
  });
});
