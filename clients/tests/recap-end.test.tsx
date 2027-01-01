/** The Season recap once the season is over (issue #3178). */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { LeagueApp } from "../src/league/LeagueApp";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { moreOfSeason, myEnd } from "../src/league/recap-end";
import { RecapEnd } from "../src/league/RecapEnd";
import { recapInput } from "../src/league/recap-input";
import type { RecapInput } from "../src/league/recap-text";
import { SeasonSheet } from "../src/share/sheets";
import { leagueCode } from "./league-code";
import { fakeContext } from "./share-canvas";

beforeAll(leagueCode);
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

const NAMES: Record<string, string> = { "1": "Gridiron Ghosts", "2": "Punt Intended", "3": "Bye" };
const weeks = (...points: number[]) =>
  points.map((actual, i) => ({
    week: i + 1,
    actual,
    best: actual,
    regret: 0,
    opponent: null,
    lostWin: false,
  }));
const luck = (team: number, wins: number, pointsFor: number) => ({
  team,
  wins,
  losses: 3 - wins,
  ties: 0,
  pointsFor,
  expectedWins: 1.5,
});

const CARD = {
  season: 2026,
  weeksGraded: 17,
  moves: [],
  teams: [],
  profiles: [],
  whatif: null,
  readAt: null,
  teamNames: NAMES,
  luck: { weeks: [1], teams: [luck(1, 3, 331.7), luck(2, 1, 279), luck(3, 0, 232.2)] },
  regret: {
    opponentsKnown: true,
    weeks: 3,
    blunders: [],
    teams: [
      { team: 1, regret: 12, actual: 1, best: 1, winsLost: 0, weeks: weeks(101.5, 140.2, 90) },
      { team: 2, regret: 40.4, actual: 1, best: 1, winsLost: 1, weeks: weeks(100, 99, 80) },
      { team: 3, regret: 8, actual: 1, best: 1, winsLost: 0, weeks: weeks(70, 71, 91.2) },
    ],
  },
  allLeague: { first: [], second: [], pickup: null, benched: null, weeks: 17, over: true },
} as unknown as TransactionCard;

const CHAMPION = { team: 1, name: "Gridiron Ghosts" };
const bracket = (team: number, state: string): RecapInput =>
  recapInput(
    CARD,
    undefined,
    { champion: CHAMPION, mine: { team, name: NAMES[team]!, state } },
    { words: null },
  );
const GUILLOTINE = recapInput({ ...CARD, luck: null }, undefined, null, {
  words: "You finished 2nd of 3, out in week 3",
});

describe("how your season ended", () => {
  it("tells first, middle and last place, each with a true sentence", () => {
    expect(myEnd(bracket(1, "Champion"), 1)).toEqual({
      team: 1,
      name: "Gridiron Ghosts",
      finish: "You won the title",
      place: "1st of 3 in the regular season",
      record: "3-0",
      line: "You won it all, after 3 wins in the regular season.",
    });
    expect(myEnd(bracket(2, "Out in the final"), 2)).toMatchObject({
      finish: "Out in the final",
      place: "2nd of 3 in the regular season",
      record: "1-2",
      line: "Your best week was week 1: 100.0 points.",
    });
    expect(myEnd(bracket(3, "Missed the playoffs"), 3)).toMatchObject({
      finish: "Missed the playoffs",
      place: "3rd of 3 in the regular season",
      line: "Your best week was week 3: 91.2 points, the most in the league that week.",
    });
  });

  it("tells a guillotine league's ending in its own words, with no record", () => {
    expect(myEnd(GUILLOTINE, 2)).toMatchObject({
      finish: "You finished 2nd of 3, out in week 3",
      place: null,
      record: null,
      line: "Your best week was week 1: 100.0 points.",
    });
  });

  it("says a place once where there were no playoffs, and falls back to points", () => {
    const bare = recapInput({ ...CARD, regret: null }, undefined, null, {
      words: "Finished 3rd of 3",
    });
    expect(myEnd(bare, 3)).toMatchObject({
      finish: "Finished 3rd of 3",
      place: null,
      line: "You scored 232.2 points in the regular season.",
    });
    expect(myEnd({ ended: { words: null } }, 3)).toMatchObject({
      finish: "The season is over",
      line: null,
    });
  });
});

describe("more of this season", () => {
  const of = { you: 2, platform: "sleeper" as const, leagueId: "9" };
  const names = (more: Partial<Parameters<typeof moreOfSeason>[0]> = {}) =>
    moreOfSeason({ ...of, input: bracket(2, "Out in the final"), ...more }).map((r) => r.name);

  it("lists every page the league has, with your bench points", () => {
    expect(names()).toEqual([
      "The season's yearbook",
      "All-league team",
      "Your best possible draft",
      "Left on your bench",
      "Record book",
      "Lineup record",
    ]);
    const rows = moreOfSeason({ ...of, input: bracket(2, "Out in the final") });
    expect(rows.find((r) => r.tab === "regret")?.figure).toEqual({ text: "40.4", under: "points" });
  });

  it("leaves out what the league doesn't have", () => {
    expect(names({ input: GUILLOTINE })).not.toContain("Record book");
    expect(names({ platform: "yahoo" })).toEqual([
      "All-league team",
      "Left on your bench",
      "Record book",
      "Lineup record",
    ]);
    const best = { ...CARD, allLeague: undefined, regret: { ...CARD.regret!, bestBall: true } };
    const input = recapInput(best as unknown as TransactionCard, undefined, null, { words: null });
    expect(names({ input })).toEqual(["The season's yearbook", "Record book", "Lineup record"]);
  });

  it("names an ESPN draft by league and season, and offers none without the season", () => {
    const input = bracket(2, "Out in the final");
    const draft = moreOfSeason({ ...of, platform: "espn", input }).find((r) =>
      r.name.includes("draft"),
    );
    expect(draft?.href).toBe("/app/hindsight/?site=espn&draft=9&season=2026#from-recap");
    const { season: _, ...undated } = input;
    expect(names({ platform: "espn", input: undated })).not.toContain("Your best possible draft");
  });
});

describe("the finished recap", () => {
  const page = (input: RecapInput, you: number | null) =>
    render(<RecapEnd input={input} you={you} platform="sleeper" leagueId="9" />);

  it("says how yours ended once, then your awards, the league's and the rest", () => {
    const { container } = page(bracket(2, "Out in the final"), 2);
    const headings = screen.getAllByRole("heading").map((h) => h.textContent);
    expect(headings).toEqual([
      "The 2026 season",
      "Your awards",
      "The league's awards",
      "More of this season",
    ]);
    expect(container.querySelector(".otl-off-finish")?.textContent).toBe("Out in the final");
    expect(screen.getAllByText("Out in the final")).toHaveLength(1);
    expect(container.querySelector(".otr-grid")?.textContent).toContain("Champion");
  });

  it("does not hand a champion the title twice", () => {
    const { container } = page(bracket(1, "Champion"), 1);
    expect(screen.getByText("You won the title")).toBeTruthy();
    expect(container.querySelector(".otr-grid")?.textContent ?? "").not.toContain("Champion");
  });

  it("leads with the champion when nobody's own team is known", () => {
    const { container } = page(bracket(2, "Out in the final"), null);
    expect(container.querySelector(".otl-leadcard .otl-kicker")?.textContent).toBe("Champion");
    expect(screen.queryByText("Your awards")).toBeNull();
  });

  it("has one Share button, which copies the awards as text", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      () => fakeContext().context,
    );
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    page(bracket(2, "Out in the final"), 2);
    expect(screen.queryByRole("button", { name: "Copy as text" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    fireEvent.click(await screen.findByRole("button", { name: "Copy as text" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Copied" })).toBeTruthy());
    expect(writeText.mock.calls[0]?.[0]).toContain("Champion: Gridiron Ghosts");
  });

  it("still shares the text where there is no picture to make", () => {
    render(<SeasonSheet result={null} text="Season recap" onClose={() => undefined} />);
    expect(screen.getByText(/There is no picture for this season/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy as text" })).toBeTruthy();
    expect(screen.queryByText(/made on your device/)).toBeNull();
  });
});

describe("the way back", () => {
  const ODDS = {
    mine: 2,
    swings: [],
    playoffTeams: 2,
    teamNames: NAMES,
    teams: [],
    weeks: [],
    bracket: {
      round: "done",
      rounds: [],
      teams: [
        { team: 1, state: "champion", outRound: null },
        { team: 2, state: "out", outRound: "final" },
      ],
    },
  };
  const fetch: LeagueFetch = (url) => {
    const body = url.includes("/transactions") ? CARD : url.includes("/playoff-odds") ? ODDS : null;
    return Promise.resolve({
      status: body === null ? 404 : 200,
      json: () => Promise.resolve(body ?? {}),
    });
  };
  const back = (to: string) => screen.findByRole("button", { name: new RegExp(`^Back to ${to}`) });

  it("leads to the recap from a page opened there, and to More from the list", async () => {
    const kept = new Map<string, string>();
    const store = {
      getItem: (key: string) => kept.get(key) ?? null,
      setItem: (key: string, value: string) => void kept.set(key, value),
    };
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" }));
    saveChoice(store, { leagueId: "1180208371531350016", username: "me", name: "L" });
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => 0}
        startHash="#recap"
      />,
    );
    const more = await screen.findByRole("region", { name: "More of this season" });
    await back("More");
    fireEvent.click(within(more).getByRole("button", { name: /Left on your bench/ }));
    fireEvent.click(await back("Season recap"));
    await screen.findByRole("region", { name: "More of this season" });
    // The same page from the list goes back to the list.
    fireEvent.click(await back("More"));
    fireEvent.click(await screen.findByRole("button", { name: "Lineup regret" }));
    await back("More");
    expect(screen.queryByRole("button", { name: /^Back to Season recap/ })).toBeNull();
  });
});
