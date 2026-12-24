/**
 * Lineup answers as the server really sends them (#1076): recorded by
 * scripts/record_lineup.py from the backend's own made-up league. A field the server
 * leaves out (`exclude_if`, marked `x-omitted`) is absent here, never null, which is what
 * the generated types now say; every answer must match the schema, and the page must
 * draw each one. CI records afresh and points OTC_RECORDED_LINEUP at the new file.
 */
import { cleanup, render } from "@testing-library/preact";
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut } from "../src/core/api.gen";
import { LineupView } from "../src/league/Lineup";
import committed from "./fixtures/lineup-recorded.json";
import { problemsWith } from "./schema";

afterEach(cleanup);

const fresh = process.env.OTC_RECORDED_LINEUP;
const answers = (fresh ? JSON.parse(readFileSync(fresh, "utf8")) : committed) as Record<
  string,
  Record<string, unknown>
>;
const NOW = Date.parse("2026-12-15T12:00:00Z");

function sure(lineup: LineupOut): string {
  const { container } = render(<LineupView lineup={lineup} now={NOW} onRefresh={() => {}} />);
  return container.querySelector(".otl-sure")?.textContent ?? "";
}

describe("the Lineup answers the server really sends", () => {
  it("cover an ordinary week, a knockout league, games under way, rain and rain still being read", () => {
    expect(Object.keys(answers).sort()).toEqual([
      "knockout",
      "live",
      "ordinary",
      "rain",
      "rain-pending",
    ]);
  });

  it.each(Object.entries(answers))("%s matches the schema, with no omitted field null", (_n, a) => {
    expect(problemsWith(a, "LineupOut")).toEqual([]);
    const seen = JSON.stringify(a);
    for (const key of ["survive", "live", "rainPending", "rain", "locked", "scored", "kickoff"]) {
      expect(seen).not.toContain(`"${key}":null`);
      expect(seen).not.toContain(`"${key}": null`);
    }
  });

  it.each(Object.entries(answers))("%s is drawn by the Lineup page", (_n, a) => {
    expect(() => sure(a as unknown as LineupOut)).not.toThrow();
  });

  it("says tested for an ordinary week and estimates only for a knockout league (#1061)", () => {
    expect("survive" in answers.ordinary!).toBe(false);
    expect(sure(answers.ordinary! as unknown as LineupOut)).toContain("tested");
    cleanup();
    expect("survive" in answers.knockout!).toBe(true);
    expect(sure(answers.knockout! as unknown as LineupOut)).toBe("How sure: estimates only.");
  });
});
