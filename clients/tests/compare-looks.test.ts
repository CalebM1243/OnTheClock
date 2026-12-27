// The counting behind `npm run compare:looks` (scripts/looks-diff.mjs).
import { describe, expect, it } from "vitest";

import { changedFirst, differences, line, share } from "../scripts/looks-diff.mjs";

/** A picture of gray levels, row by row. */
function picture(rows: number[][]) {
  const width = rows[0]!.length;
  const data = new Uint8ClampedArray(rows.flat().flatMap((grey) => [grey, grey, grey, 255]));
  return { data, width, height: rows.length };
}

const pixel = (mask: Uint8ClampedArray, index: number) => [...mask.slice(index * 4, index * 4 + 4)];

describe("differences", () => {
  it("finds nothing in a picture compared with itself", () => {
    const same = picture([
      [0, 100],
      [200, 255],
    ]);
    expect(differences(same, same, 0)).toMatchObject({ changed: 0, total: 4 });
  });

  it("passes over a color off by no more than the limit, and counts one past it", () => {
    const found = differences(picture([[100, 100]]), picture([[112, 113]]), 12);
    expect(found.changed).toBe(1);
    expect(pixel(found.mask, 1)).toEqual([230, 20, 60, 255]);
    expect(pixel(found.mask, 0)).toEqual([215, 215, 215, 255]);
  });

  it("counts every pixel only one of the pictures reaches", () => {
    const short = picture([[10, 10]]);
    const tall = picture([
      [10, 10, 10],
      [10, 10, 10],
    ]);
    for (const [a, b] of [
      [short, tall],
      [tall, short],
    ] as const) {
      expect(differences(a, b, 12)).toMatchObject({
        changed: 4,
        total: 6,
        width: 3,
        height: 2,
      });
    }
  });
});

describe("the report", () => {
  const shot = (name: string, changed: number) => ({
    name,
    device: "phone",
    scheme: "dark",
    changed,
    total: 100_000,
  });

  it("lists only what changed, the most changed first", () => {
    const found = changedFirst([shot("a", 10), shot("b", 0), shot("c", 500)]);
    expect(found.map((one) => one.name)).toEqual(["c", "a"]);
  });

  it("says one line a page, and never 0.0% for a change", () => {
    expect(line(shot("waivers", 3200))).toBe("waivers phone dark 3.2%");
    expect(line(shot("waivers", 1))).toBe("waivers phone dark <0.1%");
    expect(share({ changed: 0, total: 0 })).toBe(0);
  });
});
