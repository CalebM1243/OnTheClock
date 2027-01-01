/** "Since last season" in the player view (issue #3121): its words and links. */
import { render, screen, cleanup } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SinceLine } from "../src/core/api.gen";
import { loadSince, SinceLast } from "../src/player/SinceLast";
import { heldSince, offSeason } from "../src/player/since-season";

afterEach(cleanup);

const EMPTY = {
  team: null,
  beforeTeam: null,
  name: null,
  what: null,
  share: null,
  now: null,
  before: null,
  days: null,
  games: null,
  rank: null,
  position: null,
  perGame: null,
  injury: null,
  age: null,
  college: null,
  round: null,
  pick: null,
};
const line = (kind: SinceLine["kind"], more: Partial<SinceLine> = {}): SinceLine => ({
  ...EMPTY,
  kind,
  ...more,
});

const LAST = line("last_season", { position: "WR", rank: 12, games: 15, perGame: 14.2 });

function place(leagueId: string, lines: SinceLine[], seasons: object[] = []) {
  const asked: string[] = [];
  const fetch = vi.fn((url: string) => {
    asked.push(url);
    const body = url.includes("/since-last-season")
      ? { playerId: "7", season: 2026, lines }
      : { playerId: "7", seasons, missed: [], firstSeason: false, closed: null };
    return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
  });
  const at = {
    fetch,
    serverUrl: "https://example.test",
    token: "t",
    platform: "sleeper" as const,
    storage: { getItem: () => null },
    leagueId,
  };
  return { at, asked };
}

describe("Since last season", () => {
  it("says each fact with the page it comes from", async () => {
    const { at } = place("", [
      LAST,
      line("new_club", { team: "CHI", beforeTeam: "LAR" }),
      line("work_left", { team: "CHI", what: "targets", share: 0.31 }),
      line("missed", { games: 6, injury: "Hamstring" }),
      line("age", { age: 31, position: "WR" }),
    ]);
    render(<SinceLast at={at} playerId="7" />);
    await screen.findByText(/WR12 in 15 games, 14.2 points a game/);
    screen.getByText(/New club: Bears, was with the Rams/);
    screen.getByText(/31% of the Bears' targets went with players who left/);
    screen.getByText(/Missed 6 games hurt, hamstring/);
    screen.getByText(/31 when the season starts/);
    screen.getByText("Numbers from 2026.");
    const [club] = screen.getAllByRole("link", { name: "Bears page" });
    expect(club?.getAttribute("href")).toBe("/app/teams/#team/CHI");
  });

  it("has words for every other kind", async () => {
    const { at } = place("", [
      line("rookie", { team: "CHI", college: "State", round: 1, pick: 9 }),
      line("no_club", { beforeTeam: "KC" }),
      line("new_quarterback", { team: "CHI", name: "Made Up" }),
      line("ending", { what: "throws", now: 31, before: 22.5, games: 8 }),
      line("average_pick", { now: 41, before: 55, days: 30 }),
      line("added", { team: "CHI", name: "New Man", position: "WR", round: 2 }),
    ]);
    render(<SinceLast at={at} playerId="7" />);
    await screen.findByText(/Picked in round 1, pick 9, by the Bears, from State/);
    screen.getByText(/No club now, was with the Chiefs/);
    screen.getByText(/Made Up, who threw most for the Bears last season, has left/);
    screen.getByText(/31 passes a game in his last 8 games, 22.5 before/);
    screen.getByText(/Average pick 41, was 55 30 days ago/);
    screen.getByText(/The Bears added New Man, a WR, in round 2/);
  });

  it("takes last season from the league's own scoring", async () => {
    const year = { year: 2026, rank: 9, games: 15, perGame: 16.5 };
    const { at } = place("123", [LAST], [year]);
    const got = await loadSince(at, "7");
    expect(got?.lines[0]).toMatchObject({ rank: 9, perGame: 16.5 });
  });

  it("leaves last season out where the league's numbers can't be read", async () => {
    const { at } = place("123", [LAST, line("age", { age: 31, position: "WR" })]);
    const got = await loadSince(at, "7");
    expect(got?.lines.map((l) => l.kind)).toEqual(["age"]);
  });

  it("asks in the scoring of the page and says nothing for no lines", async () => {
    const { at, asked } = place("", []);
    render(<SinceLast at={at} playerId="7" />);
    await vi.waitFor(() => expect(asked).toHaveLength(1));
    expect(asked[0]).toContain("/players/7/since-last-season?scoring=");
    expect(screen.queryByText("Since last season")).toBeNull();
  });

  it("keeps its first two lines for the card under a mouse", async () => {
    const { at } = place("", [LAST, line("age", { age: 31 }), line("missed", { games: 6 })]);
    render(<SinceLast at={at} playerId="42" />);
    await screen.findByText(/WR12 in 15 games/);
    expect(heldSince("sleeper:42")).toEqual([
      "WR12 in 15 games, 14.2 points a game",
      "31 when the season starts",
    ]);
    expect(heldSince("43")).toEqual([]);
  });

  it("is off while a season is played", () => {
    const on = (month: number, day: number) => offSeason(new Date(2027, month - 1, day));
    expect([on(1, 10), on(1, 11), on(9, 8), on(9, 9), on(12, 30)]).toEqual([
      false,
      true,
      true,
      false,
      false,
    ]);
  });
});
