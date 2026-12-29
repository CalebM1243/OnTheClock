import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { OutlookGame, OutlookOut } from "../src/core/api.gen";
import { loadOutlook } from "../src/outlook/load";
import { OutlookApp } from "../src/outlook/OutlookApp";
import { ageWords, clubsByPoints, partOfDay, skyWords } from "../src/outlook/words";

afterEach(cleanup);

const game = (more: Partial<OutlookGame> = {}): OutlookGame => ({
  away: "MIA",
  home: "BUF",
  kickoff: "2027-10-03T17:00:00Z",
  stadium: "Highmark Stadium",
  city: "Buffalo",
  roof: "outdoors",
  sky: "ready",
  forecastFrom: null,
  rainMm: 2.4,
  tempF: 51,
  rain: true,
  counted: true,
  awayPoints: 20.5,
  homePoints: 23.5,
  ...more,
});

describe("words", () => {
  it("says rain with the amount, dry, or only the temperature in the cold", () => {
    expect(skyWords(game())).toBe("Rain, 2.4 mm · 51°F");
    expect(skyWords(game({ rain: false, rainMm: 0 }))).toBe("No rain · 51°F");
    expect(skyWords(game({ rain: false, rainMm: 3, tempF: 20 }))).toBe("20°F");
  });

  it("says when the forecast comes, and where there is none", () => {
    const later = game({ sky: "later", forecastFrom: "2027-10-01T23:00:00Z" });
    expect(skyWords(later)).toBe(`Forecast from ${partOfDay("2027-10-01T23:00:00Z")}`);
    expect(skyWords(game({ sky: "nowhere" }))).toBe("No forecast here");
    expect(skyWords(game({ sky: "indoors" }))).toBe("");
    expect(skyWords(game({ sky: "unread" }))).toContain("couldn't be read");
  });

  it("puts the clubs with the most expected points on top, without the ones with no line", () => {
    const clubs = clubsByPoints([
      game(),
      game({ away: "NYJ", home: "NE", awayPoints: null, homePoints: null }),
      game({ away: "KC", home: "DEN", awayPoints: 27, homePoints: 17 }),
    ]);
    expect(clubs.map((c) => c.team)).toEqual(["KC", "BUF", "MIA", "DEN"]);
  });

  it("gives the age of the line", () => {
    const at = "2027-10-03T12:00:00Z";
    expect(ageWords(at, Date.parse(at) + 60_000)).toBe("1 minute ago");
    expect(ageWords(at, Date.parse(at) + 3 * 3_600_000)).toBe("3 hours ago");
  });
});

const answer = (outlook: OutlookOut, status = 200) =>
  (() => Promise.resolve(new Response(JSON.stringify(outlook), { status }))) as never;

const week = (games: OutlookGame[], n: number | null = 5): OutlookOut => ({
  season: 2027,
  week: n,
  games,
  linesReadAt: "2027-10-03T12:00:00Z",
});

function memory(token = "k".repeat(24)) {
  const kept = new Map([
    ["ontheclock.dashboard.v1", JSON.stringify({ token, draftId: null, slots: {} })],
  ]);
  return {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
  };
}

const show = (outlook: OutlookOut, status = 200) =>
  render(<OutlookApp serverUrl="" storage={memory()} fetch={answer(outlook, status)} />);

describe("the page", () => {
  it("lists each game, marks the wet one and can order by points", async () => {
    show(week([game()]));
    await screen.findByRole("heading", { name: /Miami Dolphins at BUF, Buffalo Bills/ });
    expect(screen.getByText(/Rain, 2\.4 mm/)).toBeTruthy();
    expect(document.querySelectorAll(".oto-games h3 .ont-logo")).toHaveLength(2);
    expect(document.body.textContent).toContain("Expected points: MIA 20.5, BUF 23.5");
    expect(document.body.textContent).not.toMatch(/odds|bet/i);
    fireEvent.click(screen.getByRole("button", { name: "Most expected points" }));
    expect(screen.getByRole("list", { name: "" }).textContent).toContain("BUF vs MIA23.5");
    expect(document.querySelectorAll(".oto-clubs .ont-logo")).toHaveLength(2);
  });

  it("says when the season is over", async () => {
    show(week([], null));
    await screen.findByText("The regular season is over.");
  });

  it("offers to try again when the read fails", async () => {
    show(week([]), 503);
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "We couldn't load game weather" })).toBeTruthy(),
    );
  });

  it("refuses an answer of another shape", async () => {
    const found = await loadOutlook(answer({} as OutlookOut), "", "key");
    expect(found.kind).toBe("problem");
  });
});
