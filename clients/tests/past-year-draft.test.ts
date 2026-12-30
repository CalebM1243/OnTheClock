/** The draft of a past year is played twice: in the page, and on the server for the season.
 * `backend/tests/unit/test_past_year.py` wrote this file and reads it too. */
import { describe, expect, it } from "vitest";

import { played, seatAt } from "../src/past-year/rules";
import shared from "./fixtures/past-year-draft.json";

describe("the draft of a past year", () => {
  it.each(shared.map((d) => [d.teams, d] as const))("%i teams: as the server plays it", (_, d) => {
    const table = { ...d, rounds: 13 };
    const taken = played(table, d.picks);
    expect(taken.map((t) => t.at)).toEqual(d.taken);
    expect(taken.map((t) => t.no)).toEqual(d.taken.map((_, i) => i + 1));
  });

  it("stops at the person's next pick, and at a pick that is gone", () => {
    const d = shared[2]!;
    const table = { ...d, rounds: 13 };
    expect(played(table, [])).toHaveLength(4);
    expect(played(table, d.picks.slice(0, 1)).map((t) => t.at)).toEqual(d.taken.slice(0, 19));
    const gone = d.taken[0]!;
    expect(played(table, [gone])).toHaveLength(4);
  });

  it("goes back and forth", () => {
    expect([1, 8, 9, 16, 17].map((no) => seatAt(no, 8))).toEqual([1, 8, 8, 1, 1]);
  });
});
