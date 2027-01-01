/** "Your league, the last 7 days" (#3046): the words and the card. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LeagueNewsOut, LeagueNewsRow } from "../src/core/api.gen";
import { LeagueNews, SEEN_KEY } from "../src/league/LeagueNews";
import { whatHappened, whose } from "../src/league/league-news-words";
import type { LeagueFetch } from "../src/league/load";

afterEach(cleanup);

const row = (more: Partial<LeagueNewsRow> = {}): LeagueNewsRow => ({
  playerId: "1",
  name: "Ray Mover",
  position: "RB",
  club: "KC",
  kind: "club",
  before: "NYJ",
  after: "KC",
  day: "2027-03-14",
  team: "Team Alpha",
  mine: false,
  round: 2,
  draftedBy: null,
  beside: null,
  ...more,
});

const week = (rows: LeagueNewsRow[], state: LeagueNewsOut["state"] = "ok"): LeagueNewsOut => ({
  state,
  start: "2027-03-09",
  end: "2027-03-15",
  weeks: 40,
  rows,
});

function open(answer: LeagueNewsOut, status = 200, platform: "sleeper" | "espn" = "sleeper") {
  const data = new Map<string, string>();
  const storage = {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
  const asked: string[] = [];
  const fetch: LeagueFetch = (url) => {
    asked.push(url);
    return Promise.resolve({ status, json: () => Promise.resolve(answer) });
  };
  const shown = render(
    <LeagueNews
      serverUrl="https://x.test"
      storage={storage}
      fetch={fetch}
      token="key"
      leagueId="111"
      platform={platform}
    />,
  );
  return { asked, data, shown };
}

describe("the words", () => {
  it("says what happened, never whether it is good", () => {
    expect(whatHappened(row())).toBe("Now with the Chiefs, was with the Jets.");
    expect(whatHappened(row({ kind: "gone", after: null }))).toBe(
      "Without a club, was with the Jets.",
    );
    expect(whatHappened(row({ kind: "starter", before: "2", after: "1" }))).toBe(
      "Now 1st RB on the depth chart, was 2nd.",
    );
    expect(whatHappened(row({ kind: "hurt", before: null, after: "IR" }))).toBe(
      "Now listed as IR.",
    );
    expect(whatHappened(row({ kind: "rose", before: null, after: null }))).toBe(
      "Now picked a round or more earlier than a week before.",
    );
    expect(whatHappened(row({ kind: "rookie", before: null, beside: "Old Hand" }))).toBe(
      "A rookie RB, drafted by KC, where Old Hand plays.",
    );
  });

  it("says whose he is", () => {
    expect(whose(row())).toBe("Team Alpha, round 2");
    expect(whose(row({ mine: true, round: 7 }))).toBe("Yours, round 7");
    expect(whose(row({ team: "Team Beta", draftedBy: "Team Alpha" }))).toBe(
      "Team Beta (drafted by Team Alpha, round 2)",
    );
    expect(whose(row({ team: "Team Beta", round: null }))).toBe("Team Beta");
    expect(whose(row({ kind: "rookie", beside: "Old Hand", mine: true }))).toBe(
      "Old Hand: Yours, round 2",
    );
  });
});

describe("the card", () => {
  it("shows eight rows, the rest behind a button, and marks what is new once", async () => {
    const rows = Array.from({ length: 10 }, (_, i) =>
      row({ playerId: String(i), name: `Player ${i}` }),
    );
    const { data } = open(week(rows));
    await screen.findByText("Player 0");
    expect(screen.queryByText("Player 9")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show all 10" }));
    screen.getByText("Player 9");
    screen.getByRole("img", { name: "New" });
    await waitFor(() =>
      expect(JSON.parse(data.get(SEEN_KEY) ?? "{}")).toEqual({ "111": "2027-03-14" }),
    );
  });

  it("says an empty week in one line, and steps back a week", async () => {
    const { asked } = open(week([]));
    await screen.findByText("Nothing happened to your league's players in the last 7 days.");
    // A line, not a card with a heading about nothing.
    const line = screen.getByRole("region", { name: "Your league, the last 7 days" });
    expect(line.className).not.toContain("ots-card");
    expect(screen.queryByRole("heading")).toBeNull();
    expect(screen.queryByRole("img", { name: "New" })).toBeNull();
    const before = screen.getByRole("button", { name: "Week before" });
    fireEvent.click(before);
    await screen.findByText("Nothing happened to your league's players in those 7 days.");
    screen.getByRole("region", { name: "Your league, an earlier week" });
    // The same button, so a keyboard keeps its place.
    expect(screen.getByRole("button", { name: "Week before" })).toBe(before);
    expect(asked.at(-1)).toContain("week=1");
    screen.getByRole("button", { name: "Week after" });
  });

  it("is left out for a league that is playing", async () => {
    const { shown } = open(week([], "in_season"));
    await waitFor(() => expect(shown.container.textContent).toBe(""));
  });

  it("says when the week couldn't be read", async () => {
    open(week([]), 500);
    expect(await screen.findByRole("button", { name: /Try again/ })).toBeTruthy();
  });
});

describe("an ESPN league", () => {
  it("is asked for as ESPN's", async () => {
    const { asked } = open(week([]), 200, "espn");
    await screen.findByText(/Nothing happened/);
    expect(asked[0]).toContain("platform=espn&league=111");
    expect(asked[0]).not.toContain("user=");
  });

  it("says what to do when no finished season is kept", async () => {
    open(week([], "no_copy"), 200, "espn");
    expect(await screen.findByText(/Open your league on ESPN once/)).toBeTruthy();
  });
});
