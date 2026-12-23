/** The name rule, the filters and what a name is found as. The first two tables are
 * shared with the server's `search_form` (`backend/tests/unit/test_practice_drafts.py`
 * reads the same file), so the two sides cannot drift apart. */
import { describe, expect, it } from "vitest";

import {
  NO_FINDER,
  find,
  isFinding,
  matching,
  nameMatches,
  positionsIn,
  searchForm,
  type GoneHit,
} from "../src/core/finder";
import cases from "./fixtures/name-search-cases.json";

describe("the shared name cases", () => {
  it.each(cases.forms)("reads $text as $form", ({ text, form }) => {
    expect(searchForm(text)).toBe(form);
  });

  it.each(cases.matches)("$needle in $name is $match", ({ needle, name, match }) => {
    expect(nameMatches(needle, name)).toBe(match);
  });

  it("has the cases that matter", () => {
    expect(cases.forms.length).toBeGreaterThan(25);
    expect(cases.matches.some((c) => c.match)).toBe(true);
    expect(cases.matches.some((c) => !c.match)).toBe(true);
  });
});

const row = (
  rank: number,
  name: string,
  position: "QB" | "RB" | "WR" | "TE" | "K" | "DEF" | null,
) => ({
  rank,
  playerId: `sleeper:${rank}`,
  name,
  position,
});

describe("positions and rows", () => {
  const rows = [
    row(1, "Justin Jefferson", "WR"),
    row(2, "Christian McCaffrey", "RB"),
    row(3, "Josh Allen", "QB"),
    row(4, "Travis Kelce", "TE"),
    row(5, "Bijan Robinson", "RB"),
    row(6, "Mystery Man", null),
  ];

  it("lists the positions in use in the usual order", () => {
    expect(positionsIn(rows)).toEqual(["QB", "RB", "WR", "TE"]);
    expect(positionsIn([row(1, "A", "DEF"), row(2, "B", "K"), row(3, "C", "QB")])).toEqual([
      "QB",
      "K",
      "DEF",
    ]);
    expect(positionsIn([])).toEqual([]);
  });

  it("keeps each row's rank and order whatever is filtered", () => {
    const rbs = matching(rows, { query: "", position: "RB" });
    expect(rbs.map((r) => [r.rank, r.name])).toEqual([
      [2, "Christian McCaffrey"],
      [5, "Bijan Robinson"],
    ]);
    const both = matching(rows, { query: "ro", position: "RB" });
    expect(both.map((r) => r.rank)).toEqual([5]);
    expect(matching(rows, NO_FINDER)).toEqual(rows);
    expect(matching(rows, { query: "   ", position: null })).toEqual(rows);
  });

  it("knows when a filter is on", () => {
    expect(isFinding(NO_FINDER)).toBe(false);
    expect(isFinding({ query: "  ", position: null })).toBe(false);
    expect(isFinding({ query: "a", position: null })).toBe(true);
    expect(isFinding({ query: "", position: "K" })).toBe(true);
  });
});

describe("find", () => {
  const rows = [row(1, "Justin Jefferson", "WR"), row(2, "Josh Allen", "QB")];
  const extra = [
    { playerId: "9", name: "Deep Sleeper", position: "WR" as const },
    { playerId: "1", name: "Justin Jefferson", position: "WR" as const },
  ];
  const taken: GoneHit[] = [
    { playerId: "5", name: "Marvin Harrison Jr.", position: "WR", by: "Team 7, 6.04" },
  ];
  const at = (query: string, position: "WR" | null = null) =>
    find({ query, position }, rows, extra, taken, (r) => r.playerId);

  it("finds an option, and no second row for him in the other table", () => {
    const found = at("jefferson");
    expect(found.rows.map((r) => r.rank)).toEqual([1]);
    expect(found.elsewhere).toEqual([]); // the same man by his bare id
    expect(found.none).toBe(false);
  });

  it("finds a man who is only in the who-lasts table", () => {
    const found = at("deep");
    expect(found.rows).toEqual([]);
    expect(found.elsewhere.map((r) => r.name)).toEqual(["Deep Sleeper"]);
  });

  it("finds a man already drafted, with who took him", () => {
    const found = at("marvin harrison");
    expect(found.gone.map((g) => g.by)).toEqual(["Team 7, 6.04"]);
    expect(found.none).toBe(false);
  });

  it("says none when nothing matches anywhere", () => {
    expect(at("zzz").none).toBe(true);
  });

  it("only narrows the rows by position alone, and by position and name together", () => {
    const wr = at("", "WR");
    expect(wr.rows.map((r) => r.rank)).toEqual([1]);
    expect(wr.elsewhere).toEqual([]);
    expect(wr.gone).toEqual([]);
    expect(at("", "WR").none).toBe(false);
    expect(find({ query: "", position: "K" }, rows, extra, taken, (r) => r.playerId).none).toBe(
      true,
    );
    expect(at("josh", "WR").none).toBe(true); // a quarterback is not a receiver
  });
});
