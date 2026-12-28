import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { StoryPlayerLineOut, WeekStory } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { addsUp, pairUp } from "../src/league/past-game";
import { PastGame } from "../src/league/PastGame";
import { Story } from "../src/league/Story";
import fixture from "./fixtures/story-week.json";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const STORY = fixture as unknown as WeekStory;
const GAME = STORY.games[STORY.recap.games[0]!.game]!;

const man = (name: string, position: string | null, points: number): StoryPlayerLineOut => ({
  name,
  position,
  points,
  playerId: null,
  nflTeam: null,
});

const names = (rows: ReturnType<typeof pairUp>): string[] =>
  rows.map((r) => `${r.first?.name ?? "-"}|${r.second?.name ?? "-"}`);

describe("pairing two finished lineups", () => {
  it("goes QB, RB, WR, TE, the rest by points, K, DEF", () => {
    const side = [
      man("def", "DEF", 9),
      man("k", "K", 30),
      man("lb", "LB", 3),
      man("dl", "DL", 8),
      man("te", "TE", 1),
      man("wr", "WR", 2),
      man("rb", "RB", 3),
      man("qb", "QB", 4),
    ];
    expect(names(pairUp(side, [])).map((n) => n.split("|")[0])).toEqual([
      "qb",
      "rb",
      "wr",
      "te",
      "dl",
      "lb",
      "k",
      "def",
    ]);
  });

  it("leaves a blank where a side has fewer of a position, two quarterbacks included", () => {
    const first = [man("q1", "QB", 5), man("q2", "QB", 20), man("w", "WR", 1)];
    const second = [man("q3", "QB", 10), man("r", "RB", 2)];
    expect(names(pairUp(first, second))).toEqual(["q2|q3", "q1|-", "-|r", "w|-"]);
  });

  it("keeps the answer's order on equal points and takes players without a position", () => {
    const rows = pairUp([man("a", "RB", 7), man("b", "RB", 7), man("x", null, 2)], []);
    expect(names(rows)).toEqual(["a|-", "b|-", "x|-"]);
    expect(pairUp([], [])).toEqual([]);
  });

  it("tells whether the rows add up to the side's total, to a hundredth", () => {
    const starters = [man("a", "RB", 10.111), man("b", "WR", 5)];
    expect(addsUp({ points: 15.11, starters })).toBe(true);
    expect(addsUp({ points: 15.13, starters })).toBe(false);
  });
});

/** A game whose totals are its starters' sums, so the totals may be shown. */
function game(change: Partial<WeekStory["games"][number]["first"]> = {}) {
  const side = (from: WeekStory["games"][number]["first"]) => ({
    ...from,
    points: from.starters.reduce((t, p) => t + p.points, 0),
  });
  return { ...GAME, first: { ...side(GAME.first), ...change }, second: side(GAME.second) };
}

describe("a finished game's two lineups", () => {
  it("shows every starter and bench player, the higher total unmarked, the bench closed", () => {
    const shown = game();
    const { container } = render(<PastGame game={shown} mine={null} />);
    const [starters, bench] = screen.getAllByRole("table", { hidden: true });
    expect(within(starters!).getAllByText(shown.first.starters[0]!.name).length).toBe(1);
    expect(bench).toBeTruthy();
    expect(container.querySelector("details")!.open).toBe(false);
    const totals = [...starters!.querySelectorAll(".otw-total")];
    expect(totals.map((t) => t.getAttribute("data-lower"))).toEqual(
      shown.first.points > shown.second.points ? ["false", "true"] : ["true", "false"],
    );
    expect(container.textContent).not.toMatch(/FLEX/);
  });

  it("says nothing about a total that the rows don't make", () => {
    const { container } = render(<PastGame game={game({ points: 999 })} mine={null} />);
    expect(container.querySelector(".otw-total")).toBeNull();
  });

  it("puts your side first, calls it You, and says what each left on the bench", () => {
    const shown = game({ leftOnBench: 0 });
    render(<PastGame game={shown} mine={shown.second.team} />);
    const heads = within(screen.getAllByRole("table", { hidden: true })[0]!).getAllByRole(
      "columnheader",
      { hidden: true },
    );
    expect(heads[0]!.textContent).toMatch(/^You/);
    expect(heads[2]!.textContent).toContain(shown.first.name);
    expect(
      screen.getByText(new RegExp(`${shown.first.name} left nothing on the bench\\.`)),
    ).toBeTruthy();
    expect(screen.getByText(/^You left /)).toBeTruthy();
  });

  it("has letters and no button for a player without an id", () => {
    const starters = GAME.first.starters.map((p) => ({ ...p, playerId: null }));
    const { container } = render(<PastGame game={game({ starters, bench: [] })} mine={null} />);
    expect(container.querySelector("button")).toBeNull();
  });
});

const wide = (matches: boolean): void => {
  vi.stubGlobal("matchMedia", () => ({
    matches,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
};

describe("Both lineups on the Week recap", () => {
  const page = (fetch: LeagueFetch) => (
    <Story
      serverUrl="https://example.test"
      fetch={fetch}
      token="league-token-0123456789"
      platform="sleeper"
      leagueId="1180208371531350016"
    />
  );
  const calls: string[] = [];
  const answer =
    (mine: number | null): LeagueFetch =>
    (url) => {
      calls.push(url);
      const week = Number(/week=(\d+)/.exec(url)?.[1] ?? STORY.week);
      return Promise.resolve({
        status: 200,
        json: () => Promise.resolve({ ...STORY, week, mine }),
      });
    };
  const buttons = () => screen.getAllByRole("button", { name: /^Both lineups/ });

  it("opens in place on a press, asks nothing, and a new week closes it", async () => {
    wide(false);
    calls.length = 0;
    const { container } = render(page(answer(GAME.first.team)));
    await screen.findByRole("heading", { name: `Week ${STORY.week} recap` });
    expect(buttons().length).toBe(STORY.games.length);
    expect(container.querySelector(".otw-past")).toBeNull();
    fireEvent.click(buttons()[0]!);
    await waitFor(() => expect(container.querySelector(".otw-past")).toBeTruthy());
    expect(buttons()[0]!.getAttribute("aria-expanded")).toBe("true");
    expect(calls.length).toBe(1);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "2" } });
    await screen.findByRole("heading", { name: "Week 2 recap" });
    await waitFor(() => expect(buttons().length).toBe(STORY.games.length));
    expect(container.querySelector(".otw-past")).toBeNull();
  });

  it("starts with your own game open where there is room, and no other", async () => {
    wide(true);
    const { container } = render(page(answer(GAME.first.team)));
    await waitFor(() => expect(container.querySelector(".otw-past")).toBeTruthy());
    expect(container.querySelectorAll(".otw-past").length).toBe(1);
  });
});
