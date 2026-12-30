/** The rest of the Draft page before a draft (#3152): the first rounds and the plan. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DraftPrep, playable } from "../src/dashboard/DraftPrep";
import type { NextLeague } from "../src/dashboard/lobby-read";
import type { DraftDay } from "../src/league/draft-day";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";

const league = (platform: NextLeague["platform"]): NextLeague => ({
  platform,
  leagueId: "11",
  name: "Office",
  draftId: null,
  onNow: false,
  chosen: true,
});

const dayWith = (more: Partial<LeagueSetup> = {}): DraftDay => ({
  setup: { ...DEFAULT_SETUP, teams: 12, slot: 3, ...more },
  facts: { dateMs: null, readAt: 0, drafted: false },
});

describe("whose first rounds can be played", () => {
  it("is a snake redraft league, with the person's spot", () => {
    expect(playable(league("sleeper"), dayWith(), "casey")).toEqual({
      platform: "sleeper",
      leagueId: "11",
      user: "casey",
      spot: 3,
      teams: 12,
    });
  });

  it.each([
    ["an auction", dayWith({ auction: true })],
    ["a dynasty league", dayWith({ formatName: "dynasty" })],
    ["a rookie draft", dayWith({ rookie: { id: "11", rounds: 4, picks: [3] } })],
  ])("is not %s", (_, day) => {
    expect(playable(league("sleeper"), day, "casey")).toBeNull();
  });

  it("is not a Yahoo league", () => {
    expect(playable(league("yahoo"), dayWith(), null)).toBeNull();
  });
});

describe("under the list", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  const store = () => {
    const data = new Map<string, string>();
    return {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => void data.set(key, value),
    };
  };

  it("asks for the first rounds and counts the planned ones", async () => {
    vi.stubGlobal("fetch", (url: string) => {
      const body = url.includes("/plan")
        ? { league: "sleeper:11", rounds: [{ players: [{ playerId: "1" }] }], madeFor: 3 }
        : {};
      const status = url.includes("/plan") ? 200 : 404;
      return Promise.resolve({ status, ok: status === 200, json: () => Promise.resolve(body) });
    });
    render(
      <DraftPrep
        league={league("sleeper")}
        leagueUser="casey"
        loadDay={() => Promise.resolve(dayWith())}
        storage={store()}
        token="made-up-token-0123456789"
      />,
    );
    expect(await screen.findByRole("heading", { name: "Your first six rounds" })).toBeTruthy();
    expect(await screen.findByText(/1 of \d+ rounds planned\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open my plan" }).getAttribute("href")).toBe(
      "/app/board/#my-plan",
    );
  });
});
