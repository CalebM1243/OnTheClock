import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { StoryPlayerLineOut, WeekStory } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { addsUp, pairStarters, pairUp } from "../src/league/past-game";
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

describe("starters filled differently", () => {
  const side = (...who: [string, string, number][]) => who.map((w) => man(w[0], w[1], w[2]));
  const once = (rows: ReturnType<typeof pairStarters>, players: StoryPlayerLineOut[]): void => {
    const shown = rows.flatMap((r) => [r.first, r.second]).filter((p) => p !== null);
    expect(shown.length).toBe(players.length);
    expect(new Set(shown)).toEqual(new Set(players));
  };

  it("faces a third back with a third receiver, after the tight ends and before K and DEF", () => {
    const first = side(
      ["r1", "RB", 20],
      ["r2", "RB", 15],
      ["r3", "RB", 9],
      ["w1", "WR", 12],
      ["w2", "WR", 6],
      ["t1", "TE", 4],
      ["k1", "K", 7],
      ["d1", "DEF", 5],
    );
    const second = side(
      ["s1", "RB", 11],
      ["s2", "RB", 3],
      ["x1", "WR", 18],
      ["x2", "WR", 10],
      ["x3", "WR", 2],
      ["u1", "TE", 8],
      ["k2", "K", 9],
      ["d2", "DEF", 1],
    );
    const rows = pairStarters(first, second);
    expect(names(rows)).toEqual([
      "r1|s1",
      "r2|s2",
      "w1|x1",
      "w2|x2",
      "t1|u1",
      "r3|x3",
      "k1|k2",
      "d1|d2",
    ]);
    once(rows, [...first, ...second]);
  });

  it("faces a second quarterback with the other side's left-over player", () => {
    const first = side(["q1", "QB", 25], ["q2", "QB", 14], ["r", "RB", 8]);
    const second = side(["q3", "QB", 19], ["r2", "RB", 10], ["w", "WR", 22]);
    expect(names(pairStarters(first, second))).toEqual(["q1|q3", "r|r2", "q2|w"]);
  });

  it("leaves one blank where a side is a man short, and pairs defenders", () => {
    const first = side(["r", "RB", 8], ["w", "WR", 3], ["t", "TE", 2], ["lb", "LB", 6]);
    const second = side(["r2", "RB", 4], ["r3", "RB", 1], ["dl", "DL", 5]);
    const rows = pairStarters(first, second);
    expect(names(rows)).toEqual(["r|r2", "w|r3", "t|-", "lb|dl"]);
    once(rows, [...first, ...second]);
  });

  it("says Flex between two positions, only in the starters", () => {
    const shown = game({
      starters: side(["Back One", "RB", 9], ["Back Two", "RB", 8]),
      bench: side(["Sat Back", "RB", 2]),
    });
    shown.second = {
      ...shown.second,
      starters: side(["Other Back", "RB", 7], ["Other Wideout", "WR", 6]),
      bench: side(["Sat Wideout", "WR", 1]),
    };
    render(<PastGame game={shown} mine={shown.first.team} />);
    const [starters, bench] = screen.getAllByRole("table", { hidden: true });
    const slots = (table: HTMLElement): (string | null)[] =>
      [...table.querySelectorAll("tbody th")].map((th) => th.textContent);
    expect(slots(starters!)).toEqual(["RB", "Flex"]);
    expect([...starters!.querySelectorAll(".op-pos")].map((p) => p.textContent)).toEqual([
      "RB",
      "WR",
    ]);
    expect(slots(bench!)).toEqual(["RB", "WR"]);
  });
});
