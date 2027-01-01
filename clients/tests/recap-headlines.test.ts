/** Week recap headlines read right for a team named in the singular (issue #1556): no
 * present-tense verb stands behind a name. */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const source = readFileSync("../backend/src/ontheclock/story/builtin.py", { encoding: "utf8" });
/** The first text of each pair in the table that starts at `from`. */
function pairs(from: string, to: string, indent: number): string[] {
  const start = source.indexOf(from);
  const block = source.slice(start, source.indexOf(to, start));
  const pair = new RegExp(`^ {${indent}}\\(\\s*"([^"]*)",`, "gm");
  return [...block.matchAll(pair)].map((hit) => hit[1]!);
}
const headlines = [...pairs("WORDINGS", "\n}\n", 8), ...pairs("NO_STAR = (", "\n)\n", 4)];
const PRESENT =
  /^ (?:end|get|break|turn|lose|win|escape|score|outscore|survive|take|grind|scrape|edge|fall|hold|run|rout|pile|drop|handle|tie|split|draw|get|beat)s?\b/;

describe("week recap headlines", () => {
  it("finds them all", () => {
    expect(headlines.length).toBeGreaterThan(67);
  });

  it.each(["Team 1", "Jamie's Team", "The Aces"])("has no present tense behind %s", (team) => {
    const wrong = headlines
      .map((line) => line.replaceAll("{w}", team).replaceAll("{l}", team))
      .filter((line) =>
        line
          .split(team)
          .slice(1)
          .some((after) => PRESENT.test(after) && !/^ beat(?: |$)/.test(after)),
      );
    expect(wrong).toEqual([]);
  });
});
