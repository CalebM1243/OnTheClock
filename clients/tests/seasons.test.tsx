/** The best seasons page (#2233): what it asks the server, and what it draws. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { SeasonLeaders, SeasonRow } from "../src/core/api.gen";
import { chosenLeague, seasonsPath, type Choices } from "../src/seasons/load";
import { SeasonsApp } from "../src/seasons/SeasonsApp";

afterEach(cleanup);

const CHOICES: Choices = {
  view: "season",
  season: null,
  position: "RB",
  per: "total",
  scoring: "half",
  player: null,
};

const ROW: SeasonRow = {
  rank: 1,
  playerId: "00-0000001",
  name: "Alpha Back",
  position: "RB",
  team: "SD",
  year: 2006,
  games: 16,
  points: 481.1,
  perGame: 30.1,
  line: "348 car, 1815 yds, 28 TD",
  age: 22,
};

const answer = (rows: readonly SeasonRow[]): SeasonLeaders => ({
  first: 1999,
  last: 2025,
  season: 2025,
  rows,
  withoutBonuses: false,
  closed: null,
});

function page(store: Record<string, string> = {}) {
  const asked: string[] = [];
  render(
    <SeasonsApp
      serverUrl="http://localhost"
      storage={{
        getItem: (key) => store[key] ?? null,
        setItem: (key, value) => void (store[key] = value),
      }}
      fetch={(url) => {
        asked.push(url.replace("http://localhost", ""));
        return Promise.resolve(new Response(JSON.stringify(answer([ROW]))));
      }}
    />,
  );
  return asked;
}

const SIGNED_IN = {
  "ontheclock.dashboard.v1": JSON.stringify({ token: "a-key" }),
};

describe("the address asked for", () => {
  it("is the league's own where its scoring is chosen", () => {
    const league = { platform: "espn", leagueId: "55" } as const;
    expect(seasonsPath({ ...CHOICES, scoring: "league" }, league)).toBe(
      "/api/v1/espn/leagues/55/season-leaders?view=season&position=RB&per=total",
    );
  });

  it("carries the scoring, the year and the player where there is no league", () => {
    expect(seasonsPath({ ...CHOICES, season: 2006 }, null)).toBe(
      "/api/v1/season-leaders?view=season&position=RB&per=total&scoring=half&season=2006",
    );
    expect(seasonsPath({ ...CHOICES, view: "player", player: "00-0000001" }, null)).toContain(
      "&player=00-0000001",
    );
  });

  it("knows no league from a number that isn't one", () => {
    expect(chosenLeague({ getItem: () => "espn" })).toBeNull();
  });
});

describe("the page", () => {
  it("lists the year, and a name opens that player's seasons", async () => {
    const asked = page({ ...SIGNED_IN });
    fireEvent.click(await screen.findByRole("button", { name: "Alpha Back" }));
    await screen.findByRole("heading", { name: "Alpha Back" });
    expect(asked.at(-1)).toContain("view=player");
    expect(screen.getByText("Back to the list")).toBeTruthy();
  });

  it("shows each player's club logo beside his name", async () => {
    page({ ...SIGNED_IN });
    const name = await screen.findByRole("button", { name: "Alpha Back" });
    const logo = name.closest("li")?.querySelector("img.op-logo-img");
    expect(logo?.getAttribute("src")).toContain(`/${ROW.team?.toLowerCase()}.png`);
  });

  it("answers the tight end question with the best ever", async () => {
    const asked = page({ ...SIGNED_IN });
    await screen.findByRole("button", { name: "Alpha Back" });
    fireEvent.click(screen.getByRole("button", { name: "The best season by a tight end" }));
    await screen.findByRole("heading", { name: /best seasons by tight ends/ });
    expect(asked.at(-1)).toContain("view=best&position=TE");
  });
});
