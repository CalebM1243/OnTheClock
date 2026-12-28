/** The same player view from every page (#2267). Made-up league and player. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PlayerOpener, Tap } from "../src/player/Tap";
import { loadPlayer } from "../src/player/load";

const VIEW = { playerId: "77", games: [] };
const LEAGUE = "900000000000000001";

const stored = (entries: Record<string, string>) => ({
  getItem: (key: string) => entries[key] ?? null,
});

/** The paths asked, and an answer of `status` for each (200 with a view by default). */
function server(status: (path: string) => number = () => 200) {
  const asked: string[] = [];
  const fetch = (url: string): Promise<Response> => {
    const path = url.replace("https://site.test", "");
    asked.push(path);
    return Promise.resolve(new Response(JSON.stringify(VIEW), { status: status(path) }));
  };
  return { asked, fetch };
}

const place = (entries: Record<string, string>, fetch: ReturnType<typeof server>["fetch"]) => ({
  serverUrl: "https://site.test",
  storage: stored(entries),
  fetch,
  token: "k".repeat(24),
  platform: "sleeper" as const,
  chosen: true,
});

const SLEEPER = {
  "ontheclock.league.v1": JSON.stringify({ leagueId: LEAGUE, username: "someone" }),
};
const ESPN = {
  "ontheclock.league.platform.v1": "espn",
  "ontheclock.league.espn.v1": "12345",
};

describe("a page with no league of its own", () => {
  it("asks the chosen Sleeper league", async () => {
    const { asked, fetch } = server();
    const got = await loadPlayer(place(SLEEPER, fetch), "4");
    expect(asked).toEqual([`/api/v1/sleeper/leagues/${LEAGUE}/players/4?user=someone`]);
    expect(got).toMatchObject({ kind: "ok", leagueId: LEAGUE, platform: "sleeper" });
  });

  it("asks the chosen ESPN league by Sleeper's id", async () => {
    const { asked, fetch } = server();
    const got = await loadPlayer(place(ESPN, fetch), "4");
    expect(asked).toEqual(["/api/v1/espn/leagues/12345/players/4?from=sleeper"]);
    expect(got).toMatchObject({ kind: "ok", platform: "espn" });
  });

  it("asks for his season when no league is chosen, or the league hasn't got him", async () => {
    const none = server();
    await loadPlayer(place({}, none.fetch), "4");
    expect(none.asked).toEqual(["/api/v1/players/4"]);
    const unknown = server((path) => (path.includes("/leagues/") ? 404 : 200));
    const got = await loadPlayer(place(SLEEPER, unknown.fetch), "4");
    expect(unknown.asked.at(-1)).toBe("/api/v1/players/4");
    expect(got).toMatchObject({ kind: "ok", leagueId: "" });
  });
});

describe("the opener", () => {
  afterEach(() => {
    cleanup();
    localStorage.clear();
    vi.unstubAllGlobals();
  });

  async function open(draft: boolean): Promise<string[]> {
    const asked: string[] = [];
    vi.stubGlobal("fetch", (url: string) => {
      asked.push(url);
      return Promise.resolve(new Response("{}", { status: 404 }));
    });
    const player = {
      playerId: "4",
      name: "Ann Back",
      position: "RB",
      team: "KC",
      facts: { tiles: [{ name: "Round", value: "4" }] },
    };
    render(
      <PlayerOpener platform="sleeper" {...(draft ? { place: "left" as const } : {})}>
        <Tap player={player} />
      </PlayerOpener>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Ann Back, player details" }));
    await screen.findByText("Round");
    return asked;
  }

  it("asks for him, and keeps the page's facts when nothing comes", async () => {
    const asked = await open(false);
    await waitFor(() => expect(asked.length).toBe(1));
    expect(asked[0]).toContain("/api/v1/players/4");
    expect(screen.getByText("Round")).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("asks nothing in a live draft", async () => {
    expect(await open(true)).toEqual([]);
  });
});
