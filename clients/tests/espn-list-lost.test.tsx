/**
 * A lost list of ESPN leagues is a failure, not "your last visit is over a week old" or
 * "no ESPN league yet" (issue #1002).
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut } from "../src/core/api.gen";
import { LeagueApp } from "../src/league/LeagueApp";
import { savePlatform, type LeagueFetch } from "../src/league/load";
import { startOn } from "./more-tabs";

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const BASE = {
  week: 16,
  team: "Little Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.5,
  oddsBest: 0.5,
  oddsIfTheyFix: null,
  pointsSet: 100,
  pointsBest: 100,
  weeklySource: "sleeper",
  opponentPoints: 100,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [],
  projectionsAt: "2026-12-27T15:50:00Z",
  rainPending: false,
} as LineupOut;

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

describe("a lost list of ESPN leagues (#1002)", () => {
  const KEPT = [{ leagueId: "1249989", season: 2026, readAt: "2026-12-27T15:00:00Z" }];

  function espn(list: () => Promise<unknown>, chosen: string | null = null) {
    const store = new Map<string, string>();
    const storage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
    };
    storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    savePlatform(storage, "espn");
    if (chosen !== null) storage.setItem("ontheclock.league.espn.v1", chosen);
    const fetch: LeagueFetch = (url) => {
      if (url.endsWith("/api/v1/espn/leagues")) return list() as ReturnType<LeagueFetch>;
      if (url.includes("/lineup")) return Promise.resolve(answer(200, BASE));
      return Promise.resolve(answer(404));
    };
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={storage}
        fetch={fetch}
        now={() => Date.now()}
        tabHistory={startOn("lineup")}
      />,
    );
  }

  const lost = (): Promise<unknown> => Promise.reject(new Error("lost"));
  const cutOff = (): Promise<unknown> =>
    Promise.resolve({ status: 200, json: () => Promise.reject(new Error("cut off")) });
  const refused = (): Promise<unknown> => Promise.resolve(answer(503));

  for (const [name, list] of [
    ["refused", refused],
    ["cut off halfway", cutOff],
    ["lost", lost],
  ] as const) {
    it(`${name}, with a chosen league: the lineup shows`, async () => {
      espn(list, "1249989");
      await waitFor(() => screen.getByRole("heading", { name: "Week 16 lineup" }));
      expect(screen.queryByText(/more than a week old/)).toBeNull();
    });

    it(`${name}, with none chosen: says so and Try again works`, async () => {
      let healthy = false;
      espn(() => (healthy ? Promise.resolve(answer(200, KEPT)) : list()));
      await waitFor(() => screen.getAllByRole("alert"));
      expect(screen.queryByText(/more than a week old|No ESPN league yet/)).toBeNull();
      healthy = true;
      fireEvent.click(screen.getAllByRole("button", { name: "Try again" })[0] as HTMLElement);
      await waitFor(() => screen.getByRole("heading", { name: "Week 16 lineup" }));
    });
  }

  it("a good empty list still says no league yet", async () => {
    espn(() => Promise.resolve(answer(200, [])));
    // The start page takes the tab's place, with the steps that send a league.
    await screen.findByRole("heading", { level: 1, name: "Find your team" });
    await screen.findByText("Open your league on ESPN");
  });

  it("a signed-out list shows the sign-in form", async () => {
    espn(() => Promise.resolve(answer(401)));
    await waitFor(() => screen.getByLabelText(/key/i));
  });
});
