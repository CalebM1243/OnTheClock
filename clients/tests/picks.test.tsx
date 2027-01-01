import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PickGame, PicksIn, PicksOut } from "../src/core/api.gen";
import { loadRemembered, saveRemembered } from "../src/dashboard/remembered";
import { PicksApp } from "../src/picks/PicksApp";
import type { PicksFetch } from "../src/picks/load";
import { leftToPick, outcome, stateLine, tallyLines, weekName } from "../src/picks/words";
import { picksCard, picksData } from "../src/share/picks-card";

afterEach(cleanup);

function game(away: string, home: string, extra: Partial<PickGame> = {}): PickGame {
  return {
    id: `${away}@${home}`,
    away,
    home,
    kickoff: "2027-09-12T17:00:00Z",
    state: "before",
    open: true,
    favorite: home,
    by: 3,
    awayScore: null,
    homeScore: null,
    awayRecord: null,
    homeRecord: null,
    winner: null,
    pick: null,
    sure: false,
    ...extra,
  };
}

const NONE = { right: 0, of: 0, points: 0, favoriteRight: 0 };

const WEEK: PicksOut = {
  season: 2027,
  week: 2,
  weeks: [1, 2, 19],
  games: [
    game("KC", "BUF", {
      open: false,
      state: "over",
      pick: "KC",
      winner: "KC",
      awayScore: 27,
      homeScore: 20,
      sure: true,
    }),
    game("DAL", "NYG"),
  ],
  thisWeek: { right: 1, of: 1, points: 2, favoriteRight: 0 },
  seasonTally: { right: 9, of: 16, points: 10, favoriteRight: 8 },
  longestRun: 5,
  now: "2027-09-12T18:00:00Z",
};

interface Seen {
  readonly url: string;
  readonly body: PicksIn | null;
}

function show(answer: (seen: Seen) => { status: number; body: unknown }): Seen[] {
  const map = new Map<string, string>();
  const storage = {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
  };
  saveRemembered(storage, { ...loadRemembered(storage), token: "k".repeat(24) });
  const seen: Seen[] = [];
  const fetchFn: PicksFetch = (url, init) => {
    const one = { url, body: init.body === undefined ? null : (JSON.parse(init.body) as PicksIn) };
    seen.push(one);
    const got = answer(one);
    return Promise.resolve({ status: got.status, json: () => Promise.resolve(got.body) });
  };
  render(<PicksApp serverUrl="https://otc.example" storage={storage} fetch={fetchFn} />);
  return seen;
}

describe("the Picks page", () => {
  it("shows the week, the record and what is left", async () => {
    const seen = show(() => ({ status: 200, body: WEEK }));
    await screen.findByText("Week 2: 1 of 1, the favorites had 0, 2 points with your sure game.");
    expect(screen.getByText("Season: 9 of 16, the favorites had 8. Longest run: 5.")).toBeTruthy();
    expect(screen.getByText("1 still to pick.")).toBeTruthy();
    expect(screen.getByText("Final: KC 27, BUF 20")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Share my week/ })).toBeTruthy();
    expect(seen[0]?.url).toBe("https://otc.example/api/v1/picks");
  });

  it("says the season is over once the Super Bowl is", async () => {
    const over = /The 2027 season is over/;
    const last = game("KC", "PHI", { winner: "PHI", open: false, state: "over" });
    const at = (week: number, one: PickGame) =>
      show(() => ({ status: 200, body: { ...WEEK, week, weeks: [week], games: [one] } }));
    at(22, last);
    expect(await screen.findByText(over)).toBeTruthy();
    cleanup();
    at(22, game("KC", "PHI"));
    await screen.findByRole("button", { name: /PHI/ });
    expect(screen.queryByText(over)).toBeNull();
    cleanup();
    at(19, last);
    await screen.findByRole("button", { name: /PHI/ });
    expect(screen.queryByText(over)).toBeNull();
  });

  it("sends a pick and a sure game, and asks for another week", async () => {
    const picked: PicksOut = {
      ...WEEK,
      games: [game("DAL", "NYG", { pick: "DAL" })],
      thisWeek: NONE,
    };
    const seen = show((one) => ({
      status: 200,
      body: one.body === null ? { ...WEEK, games: [game("DAL", "NYG")] } : picked,
    }));
    fireEvent.click(await screen.findByRole("button", { name: /DAL/ }));
    fireEvent.click(await screen.findByRole("button", { name: /Make it my sure pick/ }));
    await waitFor(() => expect(seen).toHaveLength(3));
    expect(seen[1]).toEqual({
      url: "https://otc.example/api/v1/picks/2027/2",
      body: { picks: [{ game: "DAL@NYG", side: "DAL" }], setSure: false, sure: null },
    });
    expect(seen[2]?.body).toEqual({ picks: [], setSure: true, sure: "DAL@NYG" });
    expect(screen.getByText("All picked. Change any until it starts.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Later" }));
    await waitFor(() => expect(seen.at(-1)?.url).toContain("/picks/2027/19"));
  });

  it("says when a game has started, and reads the week again", async () => {
    const seen = show((one) =>
      one.body === null
        ? { status: 200, body: WEEK }
        : { status: 409, body: { detail: "This game has started." } },
    );
    fireEvent.click(await screen.findByRole("button", { name: /DAL/ }));
    await screen.findByText("This game has started.");
    await waitFor(() => expect(seen).toHaveLength(3));
    expect(seen[2]?.body).toBeNull();
  });

  it("says why it has nothing, with a way to try again", async () => {
    const seen = show(() => ({ status: 503, body: { detail: "Try again in a minute." } }));
    fireEvent.click(await screen.findByRole("button", { name: /Try again/ }));
    await waitFor(() => expect(seen).toHaveLength(2));
  });
});

describe("the words", () => {
  it("name the weeks and each way a game ends", () => {
    expect([weekName(3), weekName(22)]).toEqual(["Week 3", "Super Bowl"]);
    const over = { winner: "KC", pick: "KC" };
    expect(outcome(game("KC", "BUF", over))).toBe("Right");
    expect(outcome(game("KC", "BUF", { ...over, pick: "BUF" }))).toBe("Wrong");
    expect(outcome(game("KC", "BUF", { ...over, pick: null }))).toBe("No pick");
    expect(outcome(game("KC", "BUF", { ...over, winner: "tie" }))).toBe("Tie");
    expect(stateLine(game("KC", "BUF", { state: "postponed" }))).toContain("Your pick stays");
    expect(stateLine(game("KC", "BUF", { state: "on", awayScore: 0, homeScore: 7 }))).toBe(
      "On now: KC 0, BUF 7",
    );
    expect(tallyLines({ ...WEEK, thisWeek: NONE, seasonTally: NONE })).toEqual([]);
    expect(leftToPick(WEEK)).toBe(1);
  });

  it("the shared card holds only finished games", () => {
    const data = picksData({ ...WEEK, games: [...WEEK.games, game("SF", "SEA", { pick: "SF" })] });
    expect(data?.rows).toEqual([{ pick: "KC", game: "KC at BUF", right: true }]);
    expect(picksData({ ...WEEK, games: [game("SF", "SEA", { pick: "SF" })] })).toBeNull();
    expect(data === null ? "" : picksCard(data).alt).toContain("KC right");
  });
});
