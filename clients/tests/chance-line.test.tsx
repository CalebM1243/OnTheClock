// @vitest-environment happy-dom
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MatchupCard } from "../src/league/MatchupCard";
import { ChanceContext } from "../src/league/chance-seen";
import type { LineupOut } from "../src/core/api.gen";
import {
  awayPath,
  ChanceLine,
  linePath,
  lineWords,
  runsOf,
  worthLine,
} from "../src/league/ChanceLine";
import {
  AWAY_MS,
  CHANCE_KEY,
  type Look,
  LOOK_EVERY_MS,
  looksToday,
  MOST_LOOKS,
  movedSince,
  type Whose,
  withLook,
} from "../src/league/chance-seen";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const MIN = 60_000;
/** Sunday 27 December 2026, noon where the tests run. */
const NOON = new Date(2026, 11, 27, 12, 0).getTime();

function store(): Whose["storage"] {
  const kept = new Map<string, string>();
  return {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
}

const whose = (): Whose => ({
  storage: store(),
  platform: "sleeper",
  leagueId: "L1",
  username: "me",
});

const lineup = (week = 16): LineupOut =>
  ({
    week,
    team: "Mine",
    teamId: "3",
    opponent: "Theirs",
    live: { points: 10, opponentPoints: 8, known: true, left: 3, opponentLeft: 3 },
    best: [
      {
        slot: "RB",
        player: {
          playerId: "p1",
          name: "Good One",
          scored: 10,
          locked: true,
          projected: 14,
          low: 11,
          high: 19,
        },
      },
    ],
  }) as unknown as LineupOut;

describe("the looks kept through a day", () => {
  it("has none until a first look is kept, then that look and each later one", () => {
    const who = whose();
    expect(looksToday(who, lineup(), 0.55, NOON)).toEqual([]);
    movedSince(who, lineup(), 0.55, NOON);
    expect(looksToday(who, lineup(), 0.55, NOON)).toEqual([[NOON, 0.55]]);
    expect(looksToday(who, lineup(), 0.61, NOON + MIN)).toEqual([
      [NOON, 0.55],
      [NOON + MIN, 0.61],
    ]);
    // Read back from the device, not from this page's memory.
    expect(looksToday(who, lineup(), null, NOON + 2 * MIN)).toHaveLength(2);
  });

  it("keeps nothing from a kept answer, for nobody, or without a chance", () => {
    const who = whose();
    movedSince(who, lineup(), 0.55, NOON);
    expect(looksToday(who, lineup(), 0.7, NOON + MIN, false)).toHaveLength(1);
    expect(looksToday(who, lineup(), null, NOON + MIN)).toHaveLength(1);
    expect(looksToday(null, lineup(), 0.7, NOON + MIN)).toEqual([]);
    expect(looksToday(who, lineup(), null, NOON + 2 * MIN)).toHaveLength(1);
  });

  it("is per week, per day and per team", () => {
    const who = whose();
    movedSince(who, lineup(), 0.55, NOON);
    looksToday(who, lineup(), 0.6, NOON + MIN);
    expect(looksToday(who, lineup(17), 0.6, NOON + 2 * MIN)).toEqual([]);
    expect(looksToday(who, lineup(), 0.6, NOON + 30 * 60 * MIN)).toEqual([]);
    const other = { ...lineup(), teamId: "4" } as LineupOut;
    expect(looksToday(who, other, 0.6, NOON + 2 * MIN)).toEqual([]);
    // A night game that ends after midnight still belongs to its day.
    expect(looksToday(who, lineup(), 0.6, NOON + 13 * 60 * MIN)).toHaveLength(3);
  });

  it("survives damaged looks on the device", () => {
    const who = whose();
    movedSince(who, lineup(), 0.55, NOON);
    const all = JSON.parse(who.storage.getItem(CHANCE_KEY) ?? "{}") as Record<string, object>;
    const [id] = Object.keys(all);
    who.storage.setItem(
      CHANCE_KEY,
      JSON.stringify({
        [id ?? ""]: { ...all[id ?? ""], looks: [[1, "x"], "no", [NOON + MIN, 0.4]] },
      }),
    );
    expect(looksToday(who, lineup(), null, NOON + 2 * MIN)).toEqual([
      [NOON, 0.55],
      [NOON + MIN, 0.4],
    ]);
    who.storage.setItem(
      CHANCE_KEY,
      JSON.stringify({ [id ?? ""]: { ...all[id ?? ""], looks: "none" } }),
    );
    expect(looksToday(who, lineup(), null, NOON + 2 * MIN)).toEqual([[NOON, 0.55]]);
  });
});

describe("adding a look", () => {
  it("treats a look right after the last as the same look", () => {
    const looks: Look[] = [[NOON, 0.5]];
    expect(withLook(looks, NOON + LOOK_EVERY_MS - 1, 0.9)).toBe(looks);
    expect(withLook(looks, NOON + LOOK_EVERY_MS, 0.9)).toHaveLength(2);
    expect(withLook([], NOON, 0.5)).toEqual([[NOON, 0.5]]);
  });

  it("stretches a quiet stretch instead of growing", () => {
    let looks: readonly Look[] = [[NOON, 0.5]];
    for (let i = 1; i <= 20; i += 1) looks = withLook(looks, NOON + i * MIN, 0.502);
    expect(looks).toEqual([
      [NOON, 0.5],
      [NOON + 20 * MIN, 0.502],
    ]);
    // A move ends the stretch, and its last look stays where the chance last stood there.
    looks = withLook(looks, NOON + 21 * MIN, 0.6);
    looks = withLook(looks, NOON + 22 * MIN, 0.6);
    looks = withLook(looks, NOON + 23 * MIN, 0.6);
    expect(looks.map(([at]) => (at - NOON) / MIN)).toEqual([0, 20, 21, 23]);
  });

  it("never stretches a look across a time away", () => {
    const looks: Look[] = [
      [NOON, 0.5],
      [NOON + MIN, 0.5],
    ];
    expect(withLook(looks, NOON + MIN + AWAY_MS, 0.5)).toHaveLength(3);
  });

  it("thins the older half past the most kept, keeping the first and the newest", () => {
    let looks: readonly Look[] = [];
    for (let i = 0; i < MOST_LOOKS + 50; i += 1)
      looks = withLook(looks, NOON + i * MIN, i % 2 === 0 ? 0.4 : 0.6);
    expect(looks.length).toBeLessThanOrEqual(MOST_LOOKS);
    expect(looks[0]).toEqual([NOON, 0.4]);
    expect(looks.at(-1)?.[0]).toBe(NOON + (MOST_LOOKS + 49) * MIN);
  });
});

const DAY: Look[] = [
  [NOON, 0.55],
  [NOON + 5 * MIN, 0.31],
  [NOON + 9 * MIN, 0.4],
  [NOON + 60 * MIN, 0.78],
  [NOON + 65 * MIN, 0.63],
];

describe("the line", () => {
  it("is drawn only for enough looks, over enough time, with a real move", () => {
    expect(worthLine(DAY)).toBe(true);
    expect(worthLine(DAY.slice(0, 2))).toBe(false);
    expect(worthLine(DAY.slice(0, 3))).toBe(false); // nine minutes
    const flat: Look[] = DAY.map(([at]) => [at, 0.5]);
    expect(worthLine(flat)).toBe(false);
    expect(worthLine([])).toBe(false);
    expect(render(<ChanceLine looks={DAY.slice(0, 2)} />).container.childNodes).toHaveLength(0);
  });

  it("breaks where nobody was looking, and draws a lone look as a dot", () => {
    expect(runsOf(DAY).map((run) => run.length)).toEqual([3, 2]);
    expect(linePath(DAY).match(/M/g)).toHaveLength(2);
    const lone: Look[] = [...DAY.slice(0, 3), [NOON + 60 * MIN, 0.7]];
    expect(linePath(lone).endsWith("h0")).toBe(true);
    // The time away is its own stroke, from the last look before to the first after.
    const [before, after] = [linePath(DAY).split("M")[1], linePath(DAY).split("M")[2]];
    expect(awayPath(DAY)).toBe(`M${before?.split("L").at(-1)}L${after?.split("L")[0]}`);
    expect(awayPath(DAY.slice(0, 3))).toBe("");
  });

  it("runs from the first look at the left to the newest at the right, 100% at the top", () => {
    const path = linePath([
      [NOON, 1],
      [NOON + MIN, 0],
    ]);
    expect(path).toBe("M0.0 3.0L300.0 53.0");
    // A chance outside 0 to 1 never leaves the drawing.
    expect(
      linePath([
        [NOON, 2],
        [NOON + MIN, -1],
      ]),
    ).toBe(path);
  });

  it("says where it started and how far it went, without repeating an end", () => {
    expect(lineWords(DAY)).toMatch(
      /^Started 55% at [^\u00b7]+ \u00b7 low 31% at [^\u00b7]+ \u00b7 high 78% at [^\u00b7]+$/,
    );
    // The card's "up from 55% at noon" has said the start.
    expect(lineWords(DAY, true)).toMatch(/^Low 31% at [^\u00b7]+ \u00b7 high 78% at [^\u00b7]+$/);
    // Only up: the low is the start and the high is now, so neither is said twice.
    const up: Look[] = [
      [NOON, 0.4],
      [NOON + 6 * MIN, 0.5],
      [NOON + 12 * MIN, 0.6],
    ];
    expect(lineWords(up)).toMatch(/^Started 40% at [^\u00b7]+$/);
    expect(lineWords(up, true)).toBe("");
    expect(render(<ChanceLine looks={up} startSaid />).container.querySelector("p")).toBeNull();
    expect(lineWords([])).toBe("");
  });

  it("draws the line, the even chance and the newest look, hidden from screen readers", () => {
    const view = render(<ChanceLine looks={DAY} />);
    const svg = view.container.querySelector("svg");
    expect(svg?.getAttribute("aria-hidden")).toBe("true");
    expect(svg?.querySelectorAll("path")).toHaveLength(4);
    expect(svg?.querySelector(".otl-trail-now")?.getAttribute("d")).toMatch(/^M300\.0 [\d.]+h0$/);
    expect(view.container.querySelector(".otl-trail-words")?.textContent).toBe(lineWords(DAY));
  });
});

describe("on the matchup card", () => {
  const shown = (chance: number, more: object = {}): LineupOut => ({
    ...lineup(),
    noOdds: null,
    startersKnown: true,
    oddsSet: chance,
    oddsBest: chance,
    oddsIfTheyFix: null,
    pointsSet: 100,
    opponentPoints: 90,
    holes: [],
    ...more,
  });

  const card = (who: Whose, of: LineupOut, more: { small?: boolean; kept?: boolean } = {}) =>
    render(
      <ChanceContext.Provider value={who}>
        <MatchupCard lineup={of} changes={0} {...more} />
      </ChanceContext.Provider>,
    ).container;

  /** Three looks over twenty minutes: 55%, 40%, then `last`. */
  function watched(who: Whose, last: LineupOut, more = {}): Element {
    vi.useFakeTimers({ now: NOON, toFake: ["Date"] });
    card(who, shown(0.55));
    vi.setSystemTime(NOON + 5 * MIN);
    card(who, shown(0.4));
    cleanup();
    vi.setSystemTime(NOON + 20 * MIN);
    return card(who, last, more);
  }

  it("draws the day once there is a line to draw, under the bar", () => {
    const who = whose();
    vi.useFakeTimers({ now: NOON, toFake: ["Date"] });
    expect(card(who, shown(0.55)).querySelector(".otl-trail")).toBeNull();
    cleanup();
    const container = watched(whose(), shown(0.7));
    const trail = container.querySelector(".otl-trail");
    expect(trail?.previousElementSibling?.classList.contains("otl-chance")).toBe(true);
    // "up from 55% at noon" stands over the bar, so the start isn't said again; the low is.
    expect(container.querySelector(".otl-moved")?.textContent).toContain("up from 55%");
    expect(trail?.querySelector(".otl-trail-words")?.textContent).toMatch(/^Low 40% at /);
  });

  it("leaves it to This week: the Lineup tab's small card has none, but keeps the looks", () => {
    const who = whose();
    expect(watched(who, shown(0.7), { small: true }).querySelector(".otl-trail")).toBeNull();
    expect(looksToday(who, shown(0.7), null, NOON + 20 * MIN)).toHaveLength(3);
  });

  it("keeps no look from the last visit's answer", () => {
    const who = whose();
    watched(who, shown(0.9), { kept: true });
    expect(looksToday(who, shown(0.9), null, NOON + 20 * MIN)).toHaveLength(2);
  });

  it("ends where the day ended once the last game is over", () => {
    const who = whose();
    const done = { points: 120, opponentPoints: 101, known: true, left: 0, opponentLeft: 0 };
    const container = watched(who, shown(0.97, { live: done }));
    expect(container.querySelector(".otl-match")?.getAttribute("data-stage")).toBe("final");
    expect(container.querySelector(".otl-trail")).not.toBeNull();
    expect(looksToday(who, shown(0.97), null, NOON + 20 * MIN).at(-1)).toEqual([
      NOON + 20 * MIN,
      1,
    ]);
    // A loss ends at nothing, and a first look after the end draws nothing.
    const lost = whose();
    watched(lost, shown(0.03, { live: { ...done, points: 90 } }));
    expect(looksToday(lost, shown(0.03), null, NOON + 20 * MIN).at(-1)?.[1]).toBe(0);
    cleanup();
    expect(card(whose(), shown(0.97, { live: done })).querySelector(".otl-trail")).toBeNull();
  });
});
