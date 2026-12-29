import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { EarlierSeasons } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { Past, pastNotes, seasonsPath, type PastPlace } from "../src/player/EarlierSeasons";

const PAST: EarlierSeasons = {
  playerId: "77",
  seasons: [
    {
      year: 2025,
      team: "DET",
      games: 15,
      points: 210.5,
      perGame: 14,
      rank: 8,
      ranked: 90,
      line: "200 car, 900 yds, 7 TD",
      withoutBonuses: true,
    },
  ],
  missed: [2024],
  firstSeason: false,
  closed: null,
};

const answers = (status: number, body: unknown): LeagueFetch =>
  vi.fn(() => Promise.resolve({ status, json: () => Promise.resolve(body) }));

const at = (fetch: LeagueFetch, over: Partial<PastPlace> = {}): PastPlace => ({
  fetch,
  serverUrl: "https://handcuff.example",
  token: "",
  platform: "sleeper",
  storage: localStorage,
  leagueId: "123",
  ...over,
});

const NOW = { games: 3, points: 41.2, perGame: 13.7, rank: 12, ranked: 88 };

beforeEach(() => localStorage.clear());
afterEach(cleanup);

describe("where earlier seasons are asked for", () => {
  it("is the league's address, or the scoring saved here without one", () => {
    const fetch = answers(200, PAST);
    expect(seasonsPath(at(fetch), "77")).toBe("/api/v1/sleeper/leagues/123/players/77/seasons");
    expect(seasonsPath(at(fetch, { platform: "espn" }), "-1")).toBe(
      "/api/v1/espn/leagues/123/players/-1/seasons",
    );
    expect(seasonsPath(at(fetch, { leagueId: "" }), "77")).toBe(
      "/api/v1/players/77/seasons?scoring=ppr&passTd=4&tePremium=0",
    );
  });
});

describe("the notes", () => {
  it("say a rookie, a missed year, unpaid bonuses and nothing to show", () => {
    expect(pastNotes(PAST)).toEqual(["Didn't play in 2024.", "Without bonuses."]);
    const none = { ...PAST, seasons: [], missed: [] };
    expect(pastNotes({ ...none, firstSeason: true })).toEqual(["His first season."]);
    expect(pastNotes(none)).toEqual(["No earlier seasons to show."]);
    expect(pastNotes({ ...none, closed: "Not read." })).toEqual(["Not read."]);
  });
});

describe("the section", () => {
  const draw = (fetch: LeagueFetch) =>
    render(<Past at={at(fetch)} playerId="77" now={NOW} team="DET" position="RB" />);

  it("lists this season so far above the finished ones", async () => {
    const { container } = draw(answers(200, PAST));
    await waitFor(() => expect(screen.getByText("2025")).toBeTruthy());
    const years = [...container.querySelectorAll("tbody th")].map(
      (th) => th.firstChild?.textContent,
    );
    expect(years).toEqual(["So far", "2025"]);
    expect(screen.getByText("RB8")).toBeTruthy();
    expect(screen.getByText("200 car, 900 yds, 7 TD")).toBeTruthy();
  });

  it("says it couldn't be read, and tries again", async () => {
    const fetch = vi.fn<LeagueFetch>(() =>
      Promise.resolve({ status: 500, json: () => Promise.resolve({}) }),
    );
    draw(fetch);
    await waitFor(() => expect(screen.getByText(/couldn't be read/)).toBeTruthy());
    fireEvent.click(screen.getByText("Try again"));
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
  });
});
