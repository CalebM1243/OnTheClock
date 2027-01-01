/** Site search's matching of players' names (#2079). */
import { describe, expect, it } from "vitest";

import { MOST_NAMES, nameFinder, words } from "../src/site/find-names";

const ROWS = [
  ["1", "Ja'Marr Chase", "WR", "CIN"],
  ["2", "Jaxon Smith-Njigba", "WR", "SEA"],
  ["3", "Marvin Harrison Jr.", "WR", "ARI"],
  ["4", "A.J. Brown", "WR", "PHI"],
  ["5", "Amon-Ra St. Brown", "WR", "DET"],
  ["6", "Josh Allen", "QB", "BUF"],
  ["7", "Josh Allen", "LB", "JAX"],
  ["8", "Andrés Borregales", "K", "NE"],
  ["9", "Chase Brown", "RB", "CIN"],
  [null, "No Id", "WR", null],
];

const find = nameFinder(ROWS);
const ids = (typed: string): string[] => find(typed).map((p) => p.playerId);

describe("finding a player by name", () => {
  it.each([
    ["jamarr", ["1"]],
    ["JA'MARR CH", ["1"]],
    ["chase", ["1", "9"]],
    ["smith njig", ["2"]],
    ["jsn", ["2"]],
    ["marvin harrison jr", ["3"]],
    ["mh", ["3"]],
    ["aj", ["4"]],
    ["a.j. brown", ["4"]],
    ["amonra", ["5"]],
    ["andres", ["8"]],
    ["brown chase", ["9"]],
  ])("%s", (typed, expected) => {
    expect(ids(typed)).toEqual(expected);
  });

  it("lists both of one name, with what tells them apart", () => {
    expect(find("josh al").map((p) => `${p.position} ${p.team}`)).toEqual(["QB BUF", "LB JAX"]);
  });

  it.each(["", "j", "'", "zzzz", "chase chase"])("finds nothing for %j", (typed) => {
    expect(ids(typed)).toEqual([]);
  });

  it("keeps the list's order and stops at six", () => {
    const many = Array.from({ length: 20 }, (_, i) => [`${i}`, `Sam Runner${i}`, "RB", "KC"]);
    const found = nameFinder(many)("sam");
    expect(found.map((p) => p.playerId)).toEqual(["0", "1", "2", "3", "4", "5"]);
    expect(found).toHaveLength(MOST_NAMES);
  });

  it("reads words without case, accents, dots or apostrophes", () => {
    expect(words("D’Andre  Müller Sr.")).toEqual(["dandre", "muller", "sr"]);
  });
});
