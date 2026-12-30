/**
 * Player stats as a chart (issue #3110): what can stand on each side, which players are dots,
 * the usual amount (a straight line through the dots shown) and where the names go. Pure.
 */
import type { StatRowOut } from "../core/api.gen";
import { COLUMNS, isFew, valueOf } from "./columns";

export interface Measure {
  readonly key: string;
  readonly said: string;
  /** "12.4 more points than usual" */
  readonly noun: string;
  readonly of: (row: StatRowOut) => number | null;
}

const both = (a: number | null, b: number | null): number | null =>
  a === null && b === null ? null : (a ?? 0) + (b ?? 0);

/** The page's own columns, and yards and touchdowns with rushing and receiving added. */
export const MEASURES: readonly Measure[] = [
  ...COLUMNS.map((column) => ({
    key: column.key,
    said: column.said,
    noun: column.noun ?? column.said.toLowerCase(),
    of: (row: StatRowOut) => (isFew(row, column.key) ? null : valueOf(row, column.key)),
  })),
  {
    key: "yards",
    said: "Yards run and caught",
    noun: "yards",
    of: (row) => both(row.rushYards, row.recYards),
  },
  {
    key: "touchdowns",
    said: "Touchdowns run and caught",
    noun: "touchdowns",
    of: (row) => both(row.rushTouchdowns, row.recTouchdowns),
  },
];

export const measureOf = (key: string): Measure =>
  MEASURES.find((m) => m.key === key) ?? (MEASURES[0] as Measure);

export const isMeasure = (key: string): boolean => MEASURES.some((m) => m.key === key);

export interface Pair {
  readonly label: string;
  readonly x: string;
  readonly y: string;
}

export const PAIRS: readonly Pair[] = [
  { label: "Targets and points", x: "targets", y: "points" },
  { label: "Depth and share of throws", x: "targetShare", y: "catchDepth" },
  { label: "Carries and points", x: "carries", y: "points" },
  { label: "Snaps and points", x: "snaps", y: "points" },
  { label: "Near the goal and touchdowns", x: "nearGoal", y: "touchdowns" },
  { label: "Yards and touchdowns", x: "yards", y: "touchdowns" },
];

/** Whether any player has a number there: an old season keeps no snaps. */
export const kept = (rows: readonly StatRowOut[], key: string): boolean =>
  rows.some((row) => measureOf(key).of(row) !== null);

export interface Dot {
  readonly row: StatRowOut;
  readonly x: number;
  readonly y: number;
}

/** Dots shown at a position until "Show all". */
export const BEST = 60;

/** A dot for each player with both numbers, and something across; the best `BEST` at each
 * position by the number across unless `all`. In order across, for the arrow keys. */
export function dotsOf(
  rows: readonly StatRowOut[],
  x: string,
  y: string,
  all: boolean,
): readonly Dot[] {
  const across = measureOf(x);
  const up = measureOf(y);
  const dots = rows.flatMap((row) => {
    const a = across.of(row);
    const b = up.of(row);
    return a === null || b === null || a <= 0 ? [] : [{ row, x: a, y: b }];
  });
  dots.sort((a, b) => b.x - a.x || b.y - a.y || a.row.name.localeCompare(b.row.name));
  const taken = new Map<string, number>();
  const best = dots.filter((dot) => {
    const n = (taken.get(dot.row.position) ?? 0) + 1;
    taken.set(dot.row.position, n);
    return all || n <= BEST;
  });
  return best.reverse();
}

/** The dots the line needs. */
export const LINE_FROM = 10;

export interface Line {
  readonly a: number;
  readonly b: number;
}

/** The ordinary straight line through the dots (least squares); `null` under `LINE_FROM` dots
 * or when they all stand on one value across. */
export function lineOf(dots: readonly Dot[]): Line | null {
  const n = dots.length;
  if (n < LINE_FROM) return null;
  const meanX = dots.reduce((sum, d) => sum + d.x, 0) / n;
  const meanY = dots.reduce((sum, d) => sum + d.y, 0) / n;
  const spread = dots.reduce((sum, d) => sum + (d.x - meanX) ** 2, 0);
  if (spread === 0) return null;
  const b = dots.reduce((sum, d) => sum + (d.x - meanX) * (d.y - meanY), 0) / spread;
  return { a: meanY - b * meanX, b };
}

/** How far above the usual amount he is (below is negative). */
export const over = (dot: Dot, line: Line): number => dot.y - (line.a + line.b * dot.x);

/** "12.4 more points than usual" */
export function usualWords(dot: Dot, line: Line | null, y: string): string {
  if (line === null) return "";
  const by = over(dot, line);
  const size = Math.abs(by).toFixed(1);
  if (size === "0.0") return "Right at the usual amount";
  return `${size} ${by > 0 ? "more" : "fewer"} ${measureOf(y).noun} than usual`;
}

export const amount = (value: number): string =>
  Number.isInteger(value) ? String(value) : value.toFixed(1);

/** The furthest from the line, above or below. */
export function farthest(dots: readonly Dot[], line: Line | null, count: number): readonly Dot[] {
  if (line === null) return [];
  return [...dots]
    .sort((a, b) => Math.abs(over(b, line)) - Math.abs(over(a, line)))
    .slice(0, count);
}

/** The list under the chart: the furthest above the line and the furthest below. */
export function ends(
  dots: readonly Dot[],
  line: Line | null,
  count = 10,
): { readonly above: readonly Dot[]; readonly below: readonly Dot[] } {
  if (line === null) return { above: [], below: [] };
  const ranked = [...dots].sort((a, b) => over(b, line) - over(a, line));
  return {
    above: ranked.filter((d) => over(d, line) > 0).slice(0, count),
    below: ranked
      .filter((d) => over(d, line) < 0)
      .reverse()
      .slice(0, count),
  };
}

/** "J. Chase"; a defense or a single word stays as it is. */
export function shortName(name: string): string {
  const [first = "", ...rest] = name.split(" ");
  return rest.length === 0 ? name : `${first.charAt(0)}. ${rest.join(" ")}`;
}

export interface Box {
  readonly x: number;
  readonly y: number;
  readonly w: number;
  readonly h: number;
}

const meets = (a: Box, b: Box): boolean =>
  a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

export interface Named {
  /** The dot's middle. */
  readonly x: number;
  readonly y: number;
  readonly words: string;
}

export interface Placed extends Box {
  readonly words: string;
}

/** Each name beside its dot (right, left, over, under, then further up or down) where it
 * covers no other and stays inside; one with no room is left out. */
export function placeNames(
  named: readonly Named[],
  inside: Box,
  widthOf: (words: string) => number,
  taken: readonly Box[] = [],
  h = 14,
): readonly Placed[] {
  const placed: Placed[] = [];
  for (const { x, y, words } of named) {
    const w = widthOf(words);
    const spots: readonly (readonly [number, number])[] = [
      [x + 8, y - h / 2],
      [x - 8 - w, y - h / 2],
      [x - w / 2, y - 9 - h],
      [x - w / 2, y + 9],
      [x + 8, y - h * 1.6],
      [x + 8, y + h * 0.6],
      [x - 8 - w, y - h * 1.6],
      [x - 8 - w, y + h * 0.6],
    ];
    const found = spots
      .map(([left, top]) => ({ x: left, y: top, w, h, words }))
      .find(
        (box) =>
          box.x >= inside.x &&
          box.y >= inside.y &&
          box.x + box.w <= inside.x + inside.w &&
          box.y + box.h <= inside.y + inside.h &&
          ![...taken, ...placed].some((other) => meets(other, box)),
      );
    if (found !== undefined) placed.push(found);
  }
  return placed;
}

export interface Scale {
  readonly lo: number;
  readonly hi: number;
}

/** The room a side needs: its values with a little to spare, from 0 where they start near it. */
export function scaleOf(values: readonly number[]): Scale {
  const least = Math.min(...values);
  const most = Math.max(...values);
  const spare = (most - least) * 0.06 || 1;
  const lo = least >= 0 && least - spare < (most - least) * 0.25 ? 0 : least - spare;
  return { lo, hi: most + spare };
}

export const at = (scale: Scale, value: number, from: number, to: number): number =>
  from + ((value - scale.lo) / (scale.hi - scale.lo)) * (to - from);
