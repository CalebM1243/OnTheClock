import { describe, expect, it } from "vitest";

import { namedLines, niceTicks, spreadLabels, tickText } from "../src/league/chartkit";
import { signed } from "../src/league/Charts";
import { barFraction, labelReserve, sideColumns, sidesOf } from "../src/league/DivergingBars";

describe("niceTicks", () => {
  it("picks round steps and includes zero", () => {
    expect(niceTicks(-490, 5452, 4)).toEqual([0, 2000, 4000]);
    expect(niceTicks(-9.5, 9.5, 4)).toEqual([-5, 0, 5]);
    expect(niceTicks(0, 1, 4)).toEqual([0, 0.5, 1]);
  });

  it("copes with a flat range", () => {
    expect(niceTicks(3, 3)).toEqual([3]);
  });
});

describe("tickText", () => {
  it("writes whole numbers with thousands separators", () => {
    expect(tickText(5452)).toBe("5,452");
    expect(tickText(-2000)).toBe("-2,000");
  });
});

describe("barFraction", () => {
  it("scales to the biggest value, either side of zero", () => {
    expect(barFraction(50, 100)).toBe(0.5);
    expect(barFraction(-100, 100)).toBe(1);
    expect(barFraction(0, 100)).toBe(0);
  });
  it("never exceeds the full length", () => {
    expect(barFraction(150, 100)).toBe(1);
  });
});

describe("signed", () => {
  it("never writes a signed zero", () => {
    expect(signed(-0.04)).toBe("0.0");
    expect(signed(0.04)).toBe("0.0");
    expect(signed(-0.06)).toBe("\u22120.1");
    expect(signed(1234.5)).toBe("+1234.5");
  });
});

describe("labelReserve", () => {
  it("grows with the longest label", () => {
    expect(labelReserve(["+1.0", "-1234.5"])).toBeGreaterThan(labelReserve(["+1.0"]));
    expect(labelReserve(["+1234.5"])).toBeCloseTo(7 * 0.62 + 0.8);
    expect(labelReserve([])).toBeCloseTo(3 * 0.62 + 0.8);
  });
});

describe("the zero line of the bars", () => {
  it("stands at the left when nobody lost anything", () => {
    expect(sideColumns([20.7, 6.2, 0])).toBe("1px minmax(0, 1fr)");
    expect(sideColumns([0, 0])).toBe("1px minmax(0, 1fr)");
    expect(sideColumns([])).toBe("1px minmax(0, 1fr)");
  });
  it("shares the width by the largest gain and the largest loss, so one scale holds", () => {
    expect(sideColumns([3, 1, -1])).toBe("minmax(4px, 0.2500fr) minmax(4px, 0.7500fr)");
    const { gain, loss } = sidesOf([3, 1, -1]);
    const share = loss / (loss + gain);
    // One win is as long on the left as on the right.
    expect(barFraction(-1, loss) * share).toBeCloseTo(barFraction(1, gain) * (1 - share));
  });
  it("keeps a sliver for a side with next to nothing, and gives losses alone the width", () => {
    expect(sideColumns([1000, -0.01])).toMatch(/^minmax\(4px, 0\.0000fr\)/);
    expect(sideColumns([-2, -5])).toBe("minmax(4px, 1.0000fr) minmax(4px, 0.0000fr)");
    expect(sideColumns([-3])).toBe("minmax(4px, 1.0000fr) minmax(4px, 0.0000fr)");
  });
});

describe("the lines a chart names", () => {
  const teams = [5, 3, 8, 1, 9, 2];
  it("are all of them on a laptop, and at most four on a phone", () => {
    expect([...namedLines(teams, 640, 3, 1)]).toEqual(teams);
    expect([...namedLines(teams, 332, 3, 1)].sort()).toEqual([1, 2, 3, 5]);
    expect([...namedLines(teams, 332, null, null)].sort()).toEqual([2, 5]);
    expect([...namedLines(teams, 332, 5, 5)].sort()).toEqual([2, 5]);
    expect([...namedLines(teams, 332, 99, null)].sort()).toEqual([2, 5]);
    expect([...namedLines([], 332, null, null)]).toEqual([]);
  });
});

describe("labels at the lines' ends", () => {
  const near = (ys: readonly number[]) =>
    spreadLabels(
      ys.map((y, i) => ({ team: i + 1, y })),
      13,
      288,
    );
  it("stay apart and near their lines when four lines end within 2%", () => {
    const ys = [100, 101, 103, 105];
    const at = [...near(ys).values()];
    for (let i = 1; i < at.length; i++) expect(at[i]! - at[i - 1]!).toBeGreaterThanOrEqual(13);
    expect(Math.max(...at.map((y, i) => Math.abs(y - ys[i]!)))).toBeLessThanOrEqual(36);
  });
  it("move up instead of leaving the chart at the bottom", () => {
    expect([...near([284, 285, 287, 288]).values()]).toEqual([249, 262, 275, 288]);
  });
});
