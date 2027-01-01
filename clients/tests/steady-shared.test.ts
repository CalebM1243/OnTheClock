/**
 * The Steady page's server counts by the player view's rule: both run on one file of
 * examples (`backend/tests/unit/test_steady.py` reads it too).
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { steady } from "../src/player/steady";

interface Example {
  readonly name: string;
  readonly position: string;
  readonly points: readonly number[];
  readonly games: number;
  readonly median: number;
  readonly low: number;
  readonly high: number;
  readonly best: number;
  readonly worst: number;
  readonly reached: readonly number[];
}

const EXAMPLES = JSON.parse(
  readFileSync("../backend/tests/fixtures/steady-examples.json").toString(),
) as readonly Example[];

describe("the shared examples of steady counting", () => {
  it.each(EXAMPLES)("$name", (example) => {
    const games = example.points.map((points, i) => ({
      week: i + 1,
      points,
      bye: false,
      line: null,
    }));
    const found = steady(games as never, example.position);
    expect(found).not.toBeNull();
    expect(found?.games).toHaveLength(example.games);
    expect(found?.middle).toBeCloseTo(example.median, 9);
    expect(found?.usually).toEqual([example.low, example.high]);
    expect([found?.best, found?.worst]).toEqual([example.best, example.worst]);
    expect(found?.levels.map((level) => level.reached)).toEqual(example.reached);
  });
});
