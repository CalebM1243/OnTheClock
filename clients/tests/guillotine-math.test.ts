/** The public guillotine calculator's numbers (#1379), held to the server's on the cases
 * `backend/tests/unit/test_guillotine_cases.py` also reads. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { outChance, percent, survival, TEAM_VARIANCE, type Week } from "../src/guillotine/survive";

const FILE = JSON.parse(
  readFileSync(join(__dirname, "../../backend/tests/fixtures/guillotine_cases.json"), "utf8"),
) as { variance: number; cases: (Week & { out: number })[] };

describe("the guillotine chances", () => {
  it("match the server within 0.2 points on every shared case", () => {
    expect(TEAM_VARIANCE).toBe(FILE.variance);
    expect(FILE.cases.length).toBeGreaterThanOrEqual(30);
    for (const { out, ...week } of FILE.cases) {
      const answer = survival(week);
      expect(answer.ok, JSON.stringify(week)).toBe(true);
      if (answer.ok) expect(Math.abs(answer.out - out), JSON.stringify(week)).toBeLessThan(0.002);
    }
  });

  it("give the table on the page", () => {
    const row = (above: number): string[] =>
      [18, 12, 8, 4, 2].map((teams) =>
        percent(outChance(110 + above, Array<number>(teams - 1).fill(110))),
      );
    expect(row(-20)).toEqual(["23%", "30%", "37%", "54%", "75%"]);
    expect(row(-10)).toEqual(["12%", "17%", "23%", "39%", "63%"]);
    expect(row(0)).toEqual(["6%", "8%", "13%", "25%", "50%"]);
    expect(row(10)).toEqual(["2%", "4%", "6%", "14%", "37%"]);
    expect(row(20)).toEqual(["under 1%", "1%", "2%", "7%", "25%"]);
  });

  it("says why instead of giving a strange number", () => {
    const week = { teams: 12, mine: 104.5, average: 110, lowest: 98 };
    for (const bad of [
      { ...week, lowest: 111 },
      { ...week, teams: 1 },
      { ...week, teams: 33 },
      { ...week, teams: 4.5 },
      { ...week, mine: Number.NaN },
      { ...week, average: -1 },
      { ...week, lowest: 501 },
    ]) {
      const answer = survival(bad);
      expect(answer.ok, JSON.stringify(bad)).toBe(false);
    }
  });

  it("never says 0% or 100%", () => {
    expect(percent(0)).toBe("under 1%");
    expect(percent(1)).toBe("over 99%");
    expect(percent(0.876)).toBe("88%");
  });

  it("answers within 50 ms", () => {
    survival({ teams: 32, mine: 100, average: 110, lowest: 80 }); // the points are made once
    // The fastest of five: a busy runner took 57 ms for one (12-30), a slow sum is slow each time.
    const times = [101, 102, 103, 104, 105].map((mine) => {
      const before = performance.now();
      survival({ teams: 32, mine, average: 110, lowest: 80 });
      return performance.now() - before;
    });
    expect(Math.min(...times)).toBeLessThan(50);
  });
});
