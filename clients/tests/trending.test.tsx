/** The trending page (#2199). Made-up leagues and players. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { freeWords, TrendingApp } from "../src/trending/TrendingApp";

afterEach(cleanup);

const player = (playerId: string, name: string, position: string, count: number) => ({
  playerId,
  name,
  position,
  team: "KC",
  injury: null,
  count,
  opponent: "vs BUF",
  fact: playerId === "1" ? "Pat Starter is out" : null,
});

const LISTS = {
  hours: 24,
  week: 9,
  added: [player("1", "Ann Back", "RB", 5000), player("2", "Bo Wide", "WR", 40)],
  dropped: [player("3", "Cy Tight", "TE", 90)],
};

const league = (leagueId: string, known: boolean, free: string[]) => ({
  platform: "sleeper" as const,
  leagueId,
  known,
  free,
  ids: {},
});

function page(status = 200): void {
  const stored = new Map([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24), slots: {} })],
  ]);
  render(
    <TrendingApp
      serverUrl="https://site.test"
      storage={{
        getItem: (key) => stored.get(key) ?? null,
        setItem: (key, value) => void stored.set(key, value),
      }}
      fetch={(url) =>
        Promise.resolve(
          url.endsWith("/api/v1/trending")
            ? new Response(JSON.stringify(status === 200 ? LISTS : { detail: "x" }), { status })
            : new Response("{}", { status: 404 }),
        )
      }
    />,
  );
}

describe("the trending page", () => {
  it("lists the added, the fact and the credit, and turns to the dropped", async () => {
    page();
    await screen.findByText("Ann Back");
    expect(screen.getByText("Pat Starter is out")).toBeTruthy();
    expect(screen.getByText("Adds and drops on Sleeper, last 24 hours.")).toBeTruthy();
    expect(screen.queryByText("Cy Tight")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Dropped" }));
    expect(screen.getByText("Cy Tight")).toBeTruthy();
  });

  it("shows each player's picture by his Sleeper id", async () => {
    page();
    await screen.findByText("Ann Back");
    expect(
      document.querySelector('img[src*="sleepercdn.com/content/nfl/players/thumb/1.jpg"]'),
    ).toBeTruthy();
  });

  it("keeps the Sleeper picture and opens the ESPN id in an ESPN league", async () => {
    const stored = new Map([
      ["ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24), slots: {} })],
      ["ontheclock.league.platform.v1", "espn"],
      ["ontheclock.league.espn.v1", "7"],
    ]);
    const answers: Record<string, unknown> = {
      "/api/v1/trending": LISTS,
      "/api/v1/espn/leagues": [{ leagueId: "7", season: 2026, readAt: "2026-12-24T19:00:00Z" }],
      "/api/v1/practice/espn-leagues": [{ leagueId: "7", name: "Made Up" }],
      "/api/v1/trending/leagues?espn=7": {
        leagues: [{ ...league("7", true, []), platform: "espn", ids: { "1": "4040" } }],
      },
    };
    render(
      <TrendingApp
        serverUrl="https://site.test"
        storage={{
          getItem: (key) => stored.get(key) ?? null,
          setItem: (key, value) => void stored.set(key, value),
        }}
        fetch={(url) => {
          const body = answers[url.replace("https://site.test", "")];
          return Promise.resolve(
            new Response(JSON.stringify(body ?? {}), { status: body === undefined ? 404 : 200 }),
          );
        }}
      />,
    );
    await screen.findByText("Ann Back");
    await waitFor(() => expect(document.querySelector('[data-player="4040"]')).toBeTruthy());
    const tap = document.querySelector('[data-player="4040"]');
    expect(tap?.querySelector('img[src*="/players/thumb/1.jpg"]')).toBeTruthy();
  });

  it.each([
    ["no league", []],
    ["a Sleeper league", [["ontheclock.league.v1", '{"leagueId":"12","username":"me"}']]],
    [
      "an ESPN league that doesn't list him",
      [
        ["ontheclock.league.platform.v1", "espn"],
        ["ontheclock.league.espn.v1", "7"],
      ],
    ],
  ] as const)("opens a player by name and by picture with %s", async (_, chosen) => {
    const stored = new Map<string, string>([
      ["ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24), slots: {} })],
      ...chosen,
    ]);
    const espn = chosen.length === 2;
    const answers: Record<string, unknown> = {
      "/api/v1/trending": LISTS,
      ...(espn
        ? {
            "/api/v1/espn/leagues": [
              { leagueId: "7", season: 2026, readAt: "2026-12-24T19:00:00Z" },
            ],
          }
        : {}),
    };
    render(
      <TrendingApp
        serverUrl="https://site.test"
        storage={{
          getItem: (key) => stored.get(key) ?? null,
          setItem: (key, value) => void stored.set(key, value),
        }}
        fetch={(url) => {
          const body = answers[url.replace("https://site.test", "")];
          return Promise.resolve(
            new Response(JSON.stringify(body ?? {}), { status: body === undefined ? 404 : 200 }),
          );
        }}
      />,
    );
    await screen.findByText("Ann Back");
    // His picture, by his Sleeper id, and his name.
    expect(document.querySelector('[data-player="1"]')).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ann Back" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Ann Back" }));
    await screen.findByRole("dialog", {}, { timeout: 5000 });
  });

  it("filters by position", async () => {
    page();
    await screen.findByText("Ann Back");
    fireEvent.change(screen.getByLabelText("Position"), { target: { value: "WR" } });
    expect(screen.queryByText("Ann Back")).toBeNull();
    expect(screen.getByText("Bo Wide")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Position"), { target: { value: "K" } });
    expect(screen.getByText("Nobody at this position right now.")).toBeTruthy();
  });

  it("says when the list can't be read, and offers to try again", async () => {
    page(503);
    await waitFor(() => expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy());
  });

  it("counts only the leagues that could be read", () => {
    const leagues = [league("1", true, ["7"]), league("2", true, []), league("3", false, [])];
    expect(freeWords("7", leagues)).toBe("Free in 1 of your 2 leagues");
    expect(freeWords("8", leagues)).toBeNull();
    expect(freeWords("7", [league("1", true, ["7"])])).toBe("Free in your league");
    expect(freeWords("7", [league("1", false, [])])).toBeNull();
  });
});
