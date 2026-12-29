/** The "NFL games" page under More (issue #2035). Made-up teams and players only. */
import { cleanup, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupPlayerOut, MatchupOut, NflGameOut, NflGamesOut } from "../src/core/api.gen";
import { inGame, NOBODY, sidesOf } from "../src/league/nfl-mine";
import { askAgainIn, grouped, kickoffHeading, stateWords } from "../src/league/nfl-words";
import { nflTab, NflWeek } from "../src/league/NflGames";
import { PlayerOpener } from "../src/player/Tap";
import type { TabProps } from "../src/league/types";

afterEach(cleanup);

const man = (id: string, name: string, team: string | null): LineupPlayerOut => ({
  playerId: id,
  name,
  position: "WR",
  team,
  injury: null,
  projected: 9,
  low: 4,
  high: 14,
  counted: null,
});

const game = (over: Partial<NflGameOut> = {}): NflGameOut => ({
  away: "PHI",
  home: "TB",
  kickoff: "2026-11-08T18:00:00Z",
  state: "before",
  channel: "FOX",
  awayScore: null,
  homeScore: null,
  time: null,
  ball: null,
  redZone: false,
  awayRecord: "5-3",
  homeRecord: "4-4",
  ...over,
});

const week = (games: NflGameOut[], over: Partial<NflGamesOut> = {}): NflGamesOut => ({
  week: 9,
  games,
  scores: true,
  asOf: null,
  ...over,
});

const both = {
  week: 9,
  current: true,
  mine: { bench: [man("3", "Ben Waits", "TB"), man("4", "Sal Away", "SEA")] },
  theirs: { bench: [] },
  seats: [
    { slot: "WR", mine: man("1", "Ann Field", "PHI"), theirs: man("2", "Cal Stone", "TB") },
    { slot: "WR", mine: man("5", "Dee Bye", null), theirs: null },
  ],
} as unknown as MatchupOut;

describe("whose players are in a game", () => {
  it("puts starters and bench in their game, and nobody on a bye", () => {
    const here = inGame(sidesOf(both, null), "PHI", "TB");
    expect(here.mine.map((p) => p.name)).toEqual(["Ann Field"]);
    expect(here.theirs.map((p) => p.name)).toEqual(["Cal Stone"]);
    expect(here.bench.map((p) => p.name)).toEqual(["Ben Waits"]);
    expect(inGame(sidesOf(both, null), "KC", "BUF")).toEqual(NOBODY);
  });

  it("has only mine without a matchup", () => {
    const lineup = { setSeats: [{ slot: "WR", player: man("1", "Ann Field", "PHI") }] };
    const sides = sidesOf(null, lineup as never);
    expect(sides.mine.map((p) => p.name)).toEqual(["Ann Field"]);
    expect([sides.theirs, sides.bench]).toEqual([[], []]);
    expect(sidesOf(null, null)).toEqual(NOBODY);
  });
});

describe("the order and the words", () => {
  it("shows games that are on first, then by kickoff", () => {
    const late = game({ home: "KC", kickoff: "2026-11-09T01:20:00Z" });
    const on = game({ home: "SF", state: "on", kickoff: "2026-11-09T00:00:00Z" });
    const early = game();
    expect(grouped([late, early, on]).map((g) => g.head)).toEqual([
      "On now",
      kickoffHeading(early.kickoff),
      kickoffHeading(late.kickoff),
    ]);
    expect(kickoffHeading(null)).toBe("Time not set");
  });

  it("says where each game stands", () => {
    expect(stateWords(game({ state: "on", time: "Q3 4:12" }), true)).toBe("Q3 4:12 · FOX");
    expect(stateWords(game({ state: "over" }), true)).toBe("Final");
    expect(stateWords(game({ state: "postponed" }), true)).toBe("Postponed");
    expect(stateWords(game({ state: "canceled" }), true)).toBe("Canceled");
    expect(stateWords(game({ channel: null }), true)).toBe("Not started");
    expect(stateWords(game({ channel: null }), false)).toBe("");
  });

  it("asks again in half a minute while a game is on, else at the next kickoff", () => {
    const at = Date.parse("2026-11-08T17:50:00Z");
    expect(askAgainIn([game({ state: "on" })], at)).toBe(30_000);
    expect(askAgainIn([game()], at)).toBe(600_000);
    expect(askAgainIn([game()], at + 700_000)).toBe(30_000);
    expect(askAgainIn([game({ state: "over" })], at)).toBe(3_600_000);
  });
});

describe("the page", () => {
  it("puts picking the winners and the standings on one line", () => {
    render(<NflWeek games={week([game({})])} sides={sidesOf(both, null)} />);
    const row = document.querySelector(".otl-nfl-go")!;
    const links = [...row.querySelectorAll("a")].map((link) => link.textContent);
    expect(links).toEqual(["Pick the winners", "NFL standings"]);
  });

  it("counts yours and theirs on a game, with the score and who has the ball", () => {
    const on = game({
      state: "on",
      time: "Q3 4:12",
      awayScore: 17,
      homeScore: 10,
      ball: "PHI",
      redZone: true,
    });
    render(<NflWeek games={week([on])} sides={sidesOf(both, null)} />);
    const card = document.querySelector<HTMLElement>('[data-nfl="TB"]')!;
    expect(card.textContent).toContain("1 yours, 1 theirs");
    expect(card.textContent).toContain("has the ball");
    expect(card.textContent).toContain("Near the goal line");
    expect(card.textContent).toContain("17");
    expect(card.textContent).toContain("On your bench: B. Waits");
    const yours = within(card).getByRole("list", { name: "Yours, starting in this game" });
    expect(yours.textContent).toContain("A. Field");
  });

  it("opens a benched player from the name, like every player's name", () => {
    render(
      <PlayerOpener
        platform="sleeper"
        fetch={() => new Promise<never>(() => undefined)}
        storage={store()}
        serverUrl="https://x.test"
      >
        <NflWeek games={week([game()])} sides={sidesOf(both, null)} />
      </PlayerOpener>,
    );
    const bench = document.querySelector<HTMLElement>(".otl-nfl-bench")!;
    expect(bench.textContent).toBe("On your bench: B. Waits");
    const name = within(bench).getByRole("button", { name: "B. Waits" });
    expect(name.dataset.player).toBe("3");
  });

  it("says when there are no scores, and when there are no games", async () => {
    render(<NflWeek games={week([game()], { scores: false })} sides={NOBODY} />);
    expect(screen.getByText("Scores aren't available right now.")).toBeTruthy();
    cleanup();
    render(<NflWeek games={week([], { week: null })} sides={NOBODY} />);
    await waitFor(() =>
      expect(screen.getByText(/No regular-season games right now\./)).toBeTruthy(),
    );
  });
});

function store(): TabProps["storage"] {
  const kept = new Map<string, string>([
    ["ontheclock.league.v1", JSON.stringify({ leagueId: "1180000000000000001", username: "sam" })],
    ["ontheclock.league.espn.v1", JSON.stringify({ leagueId: "123456" })],
  ]);
  return {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
}

/** The page over made-up answers; `lost`: the games can't be read. */
function open(platform: "sleeper" | "espn", lost = false): string[] {
  const asked: string[] = [];
  const answer = (status: number, body: unknown) =>
    Promise.resolve({ status, ok: status === 200, json: () => Promise.resolve(body) });
  const fetch = (url: string) => {
    asked.push(new URL(url).pathname);
    if (url.includes("/nfl/games")) return lost ? answer(500, {}) : answer(200, week([game()]));
    if (url.includes("/lineup/matchup")) return answer(200, both);
    if (url.includes("/lineup"))
      return answer(200, {
        week: 9,
        opponent: "Them",
        best: [],
        holes: [],
        changes: [],
        closeCalls: [],
        notes: [],
      });
    return answer(200, [{ leagueId: "123456", season: 2026, readAt: "2026-11-08T11:00:00Z" }]);
  };
  const props = {
    serverUrl: "https://x.test",
    token: "k".repeat(24),
    platform,
    storage: store(),
    fetch: fetch as unknown as TabProps["fetch"],
    now: () => Date.parse("2026-11-08T12:00:00Z"),
    onKey: () => undefined,
  } satisfies TabProps;
  render(nflTab.panel(props));
  return asked;
}

describe("the page over the league's answers", () => {
  it.each(["sleeper", "espn"] as const)("finds my players in a %s league", async (platform) => {
    const asked = open(platform);
    await waitFor(() => expect(document.body.textContent).toContain("1 yours, 1 theirs"));
    const id = platform === "espn" ? "123456" : "1180000000000000001";
    expect(asked).toContain(`/api/v1/${platform}/leagues/${id}/lineup/matchup`);
  });

  it("says the games couldn't be read, with a way to try again", async () => {
    open("sleeper", true);
    await waitFor(() => expect(screen.getByRole("button", { name: /Try again/ })).toBeTruthy());
  });
});
