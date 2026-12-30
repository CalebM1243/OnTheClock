// @vitest-environment happy-dom
import { cleanup, fireEvent, render, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ChanceLineOut, ChanceTurnOut, LineupOut } from "../src/core/api.gen";
import { ChanceContext, type Whose } from "../src/league/chance-seen";
import { KeptFold, looksOf, squeezed, timeOf, turnWords } from "../src/league/KeptLine";
import { OnlyPages } from "../src/league/limit";

afterEach(cleanup);

const MIN = 60_000;
const NOON = new Date(2027, 0, 3, 12, 0).getTime();
const iso = (minute: number): string => new Date(NOON + minute * MIN).toISOString();

const turn = (more: Partial<ChanceTurnOut> = {}): ChanceTurnOut => ({
  at: iso(40),
  before: 0.38,
  after: 0.71,
  player: "A. Jessup",
  by: 6,
  news: false,
  ...more,
});

const line = (teamId = "3"): ChanceLineOut => ({
  teamId,
  points: [
    { at: iso(0), until: iso(10), chance: 0.38 },
    { at: iso(40), until: iso(40), chance: 0.71 },
    { at: iso(45), until: iso(45), chance: 0.64 },
  ],
  turn: turn(),
  kickoffs: [iso(5)],
});

const lineup = {
  week: 17,
  teamId: "3",
  opponent: null,
  live: { known: true, left: 3, opponentLeft: 3 },
} as unknown as LineupOut;

function whose(status: number, body: unknown, asked: string[]): Whose {
  return {
    storage: { getItem: () => null, setItem: () => undefined },
    platform: "sleeper",
    leagueId: "9",
    username: "me",
    read: {
      serverUrl: "https://example.test",
      token: "t",
      fetch: (url: string) => {
        asked.push(url);
        return Promise.resolve({ status, json: () => Promise.resolve(body) });
      },
    },
  };
}

const BEFORE_KICKOFF = { ...lineup, live: null } as unknown as LineupOut;

function card(value: Whose, shown: LineupOut = lineup, sample = false) {
  const view = render(
    <OnlyPages.Provider value={sample ? new Set<string>() : null}>
      <ChanceContext.Provider value={value}>
        <KeptFold lineup={shown} />
      </ChanceContext.Provider>
    </OnlyPages.Provider>,
  );
  const open = (): void => {
    const fold = view.container.querySelector("details");
    if (fold === null) throw new Error("no fold");
    fold.open = true;
    fireEvent(fold, new Event("toggle"));
  };
  return { ...view, open };
}

describe("the kept line", () => {
  it("is asked for only when opened, and says the turn and the gap", async () => {
    const asked: string[] = [];
    const view = card(whose(200, line(), asked));
    expect(asked).toEqual([]);
    view.open();
    await view.findByText(/Biggest turn/);
    expect(asked[0]).toContain("/api/v1/sleeper/leagues/9/chance-line?week=17");
    const said = view.container.textContent;
    expect(said).toContain("from 38% to 71%, A. Jessup scored.");
    expect(said).toContain("Kickoffs: 12:05");
    expect(said).toContain("Dotted: nobody was looking.");
    expect(view.container.querySelector(".otl-trail-turn")).not.toBeNull();
  });

  it.each([
    ["nothing kept", 200, { teamId: "", points: [], turn: null, kickoffs: [] }],
    ["another team's line", 200, line("4")],
    ["a server without the route", 404, {}],
  ])("says there is none yet with %s", async (_, status, body) => {
    const view = card(whose(status, body, []));
    view.open();
    await waitFor(() => expect(view.getByRole("status").textContent).toContain("No line yet"));
    expect(view.container.querySelector("svg")).toBeNull();
  });

  it("is not offered before a game starts, or in the sample league", () => {
    const kept = whose(200, line(), []);
    expect(card(kept, BEFORE_KICKOFF).container.querySelector("details")).toBeNull();
    expect(card(kept, lineup, true).container.querySelector("details")).toBeNull();
  });

  it("draws a stretch where nothing changed as its two ends", () => {
    expect(looksOf(line()).map(([at]) => (at - NOON) / MIN)).toEqual([0, 10, 40, 45]);
  });

  it("gives the days between games no more room than an hour", () => {
    const thursday = NOON - 3 * 24 * 60 * MIN;
    const place = squeezed([
      [thursday, 0.5],
      [thursday + 30 * MIN, 0.6],
      [NOON, 0.6],
      [NOON + 10 * MIN, 0.7],
    ]);
    expect(place(NOON) / MIN).toBe(90);
    expect(place(NOON + 5 * MIN) / MIN).toBe(95);
    expect(timeOf(thursday, NOON)(NOON)).toMatch(/^Sun/);
    expect(timeOf(NOON, NOON + MIN)(NOON)).not.toMatch(/Sun/);
  });

  it("names nobody for news, or when nobody can be told", () => {
    expect(turnWords(turn({ news: true, player: null }))).toContain("on news, not points.");
    expect(turnWords(turn({ player: null }))).toMatch(/to 71%\.$/);
    expect(turnWords(turn({ by: -3 }))).toContain("A. Jessup lost points.");
  });
});
