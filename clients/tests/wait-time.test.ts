/** About how many minutes until your pick (issue #2118). */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import type { DraftPick, DraftSnapshot } from "../src/core/api.gen";
import { steadied, waitWords } from "../src/core/wait-time";

const START = Date.parse("2027-08-30T19:00:00Z");
const iso = (seconds: number): string => new Date(START + seconds * 1000).toISOString();

/** A board whose picks came `gaps` seconds apart. */
function board(
  gaps: readonly number[],
  over: { keepers?: number[]; status?: string; timer?: number; read?: boolean } = {},
): { snapshot: DraftSnapshot; now: number } {
  let at = 0;
  const picks = [0, ...gaps].map((gap, i) => {
    at += gap;
    return {
      pickNo: i + 1,
      isKeeper: over.keepers?.includes(i + 1) ?? false,
      pickedAt: over.read === true ? null : iso(at),
      observedAt: iso(at),
    } as DraftPick;
  });
  const snapshot = {
    status: over.status ?? "drafting",
    picks,
    onTheClock: { pickNo: picks.length + 1 },
    context: { draftId: "d", settings: { pickTimerSeconds: over.timer ?? 90 } },
  } as unknown as DraftSnapshot;
  return { snapshot, now: START + at * 1000 };
}

const said = (gaps: readonly number[], before: number, over = {}) => {
  const { snapshot, now } = board(gaps, over);
  return waitWords(snapshot, before, now);
};
const even = (seconds: number, n = 12): number[] => Array.from({ length: n }, () => seconds);

describe("the wait in words", () => {
  it("says an even pace in steps, rounded down", () => {
    expect(said(even(5), 9)).toBe("Under a minute");
    expect(said(even(30), 9)).toBe("About 2 minutes");
    expect(said(even(40), 9)).toBe("About 5 minutes");
    expect(said(even(70), 9)).toBe("About 10 minutes");
    expect(said(even(110), 9)).toBe("About 15 minutes");
    expect(said(even(200), 9)).toBe("Over 20 minutes");
  });

  it("is not moved much by one slow pick, and follows a run of autopicks at once", () => {
    expect(said([...even(40, 11), 600], 9)).toBe("About 5 minutes");
    expect(said([...even(60, 8), 2, 2, 2, 2], 9)).toBe("Under a minute");
  });

  it("takes off what the pick on the clock has used", () => {
    const { snapshot, now } = board(even(100));
    expect(waitWords(snapshot, 3, now)).toBe("About 5 minutes");
    expect(waitWords(snapshot, 3, now + 60_000)).toBe("About 2 minutes");
  });

  it("counts no gap for a keeper's pick", () => {
    // Keepers sit at picks 3 and 4: the gaps into, between and out of them don't count.
    expect(said([60, 0, 0, 0, 60, 60, 60], 9, { keepers: [3, 4] })).toBeNull();
    expect(said([60, 0, 0, 0, 60, 60, 60, 60, 60], 9, { keepers: [3, 4] })).toBe("About 5 minutes");
  });

  it("leaves out the zeros of a board read late", () => {
    expect(said([0, 0, 0, 0, 0, 0, 40, 40, 40, 40], 9, { read: true })).toBeNull();
    expect(said([0, 0, 0, 40, 40, 40, 40, 40], 9, { read: true })).toBe("About 5 minutes");
  });

  it("says nothing with little to go on, close to the turn, paused or slow", () => {
    expect(said(even(60, 4), 9)).toBeNull();
    expect(said(even(60), 2)).toBeNull();
    expect(said(even(60), 9, { status: "paused" })).toBeNull();
    expect(said(even(60), 9, { timer: 3600 })).toBeNull();
  });

  it("changes its words at most every 20 seconds, for one turn", () => {
    expect(steadied("a", "About 5 minutes", 0)).toBe("About 5 minutes");
    expect(steadied("a", "About 2 minutes", 10_000)).toBe("About 5 minutes");
    expect(steadied("a", "About 2 minutes", 20_000)).toBe("About 2 minutes");
    expect(steadied("b", "About 10 minutes", 21_000)).toBe("About 10 minutes");
    expect(steadied("b", null, 22_000)).toBeNull();
  });
});

/** The least and the likely seconds each pick of the recorded ESPN room took. The record
 * has no times, only the room's 30-second clock, said every five seconds or so. */
function recorded(): { least: number[]; likely: number[]; teams: number[] } {
  const { lines } = JSON.parse(
    readFileSync("../backend/tests/fixtures/espn/mock-12-team-ppr-2026-12.json", "utf8"),
  ) as { lines: string[] };
  const out = { least: [] as number[], likely: [] as number[], teams: [] as number[] };
  let used: number | null = null;
  for (const line of lines) {
    const [verb, first, second] = line.split(" ");
    if (verb === "SELECTING") used = 0;
    if (verb === "CLOCK" && used !== null) {
      used = Math.max(used, (30_000 - Number(second)) / 1000);
    }
    if (verb === "SELECTED" && used !== null) {
      out.least.push(used);
      out.likely.push(used + 2.5);
      out.teams.push(Number(first));
      used = null;
    }
  }
  return out;
}

const AT_LEAST: Record<string, number> = {
  "Under a minute": 0,
  "About 2 minutes": 90,
  "About 5 minutes": 300,
  "About 10 minutes": 600,
  "About 15 minutes": 900,
  "Over 20 minutes": 1200,
};

/** How often the turn came before the time said, when the words are read after each pick
 * for every turn of every team with three picks or more to go. */
function replay(likely: readonly number[], least: readonly number[], turns: readonly number[][]) {
  let early = 0;
  let all = 0;
  for (let at = 1; at < likely.length; at += 1) {
    const { snapshot, now } = board(likely.slice(0, at - 1));
    for (const picks of turns) {
      const next = picks.find((index) => index >= at);
      if (next === undefined) continue;
      const words = waitWords(snapshot, next - at, now);
      if (words === null) continue;
      const real = least.slice(at, next).reduce((sum, gap) => sum + gap, 0);
      all += 1;
      if (real < (AT_LEAST[words] ?? 0)) early += 1;
    }
  }
  return { early, all };
}

describe("how often the turn comes before the time said", () => {
  it("is under 1 in 10 on the recorded ESPN room", () => {
    const { least, likely, teams } = recorded();
    const turns = [...new Set(teams)].map((team) => teams.flatMap((t, i) => (t === team ? i : [])));
    const { early, all } = replay(likely, least, turns);
    console.log(`early in the recorded room: ${early} of ${all}`);
    expect(all).toBeGreaterThan(500);
    expect(early / all).toBeLessThan(0.1);
  });

  // That room went fast. Made-up slower ones: a quarter of the teams on autopick, the
  // others mostly quick and now and then slow, drawn from a fixed seed.
  it("is under 1 in 10 on made-up slower rooms", () => {
    let seed = 7;
    const random = (): number => (seed = (seed * 48271) % 2147483647) / 2147483647;
    let early = 0;
    let all = 0;
    for (let draft = 0; draft < 20; draft += 1) {
      const auto = Array.from({ length: 12 }, () => random() < 0.25);
      const gaps = Array.from({ length: 120 }, (_, i) =>
        auto[i % 12] === true
          ? 2 + random() * 3
          : random() < 0.15
            ? 60 + random() * 30
            : 10 + random() * 45,
      );
      const turns = Array.from({ length: 12 }, (_, team) =>
        gaps.flatMap((_gap, i) => (i % 12 === team ? i : [])),
      );
      const one = replay(gaps, gaps, turns);
      early += one.early;
      all += one.all;
    }
    console.log(`early in made-up rooms: ${early} of ${all}`);
    expect(all).toBeGreaterThan(5000);
    expect(early / all).toBeLessThan(0.1);
  });
});
