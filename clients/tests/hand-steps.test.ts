/** The moves of the hand-off to ESPN or Sleeper (issue #2003): their order, and what the
 * lineup read afterwards says of each. Made-up players. */
import { describe, expect, it } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSeatOut, WaiverAdvice } from "../src/core/api.gen";
import { slotTakes } from "../src/league/cover";
import {
  handWords,
  lineupLines,
  pickupLines,
  planLineup,
  seating,
  stepText,
  type LineupStep,
  type Pickup,
} from "../src/league/hand-steps";

const NOW = Date.parse("2026-12-27T15:00:00Z");

const player = (name: string, position: string, more: Partial<LineupPlayerOut> = {}) =>
  ({
    playerId: name,
    name,
    position,
    team: "KC",
    injury: null,
    projected: 10,
    counted: null,
    low: 3,
    high: 18,
    kickoff: "2026-12-27T18:00:00Z",
    ...more,
  }) satisfies LineupPlayerOut;

const swap = (start: LineupPlayerOut, sit: LineupPlayerOut | null) => ({
  start,
  sit,
  pointsChange: 1,
  oddsChange: 0.01,
  moves: [],
});

function lineup(seats: readonly LineupSeatOut[], more: Partial<LineupOut> = {}): LineupOut {
  return { setSeats: seats, best: [], changes: [], holes: [], ...more } as unknown as LineupOut;
}

/** Makes the steps on the seats one by one, as a person would, and fails on one that can't
 * be made: only a player on the bench, into a spot that takes him, with who was said there. */
function follow(seats: readonly LineupSeatOut[], steps: readonly LineupStep[]): LineupSeatOut[] {
  const now = seats.map((s) => ({ ...s }));
  for (const step of steps) {
    expect(step.slot).not.toBeNull();
    expect(now.some((s) => s.player?.playerId === step.player.playerId)).toBe(false);
    expect(slotTakes(step.slot as string, step.player.position)).toBe(true);
    const at = now.find(
      (s) => s.slot === step.slot && s.player?.playerId === step.out?.playerId,
    ) as { player: LineupPlayerOut | null };
    expect(at).toBeDefined();
    at.player = step.player;
  }
  return now;
}

const RB1 = player("Back One", "RB");
const RB2 = player("Back Two", "RB");
const WR1 = player("Catch One", "WR");
const WR2 = player("Catch Two", "WR");
const SEATS: LineupSeatOut[] = [
  { slot: "RB", player: RB1 },
  { slot: "WR", player: WR1 },
  { slot: "FLEX", player: RB2 },
];

describe("the order of the moves", () => {
  it("frees a spot first where the new player needs another one's", () => {
    // Catch Two comes in for Back One: he can't take the RB spot, so Back Two moves there.
    const view = lineup(SEATS, { changes: [swap(WR2, RB1)] });
    const steps = planLineup(view);
    expect(steps.map((s) => stepText(s, "sleeper"))).toEqual([
      "Tap FLEX, choose Catch Two",
      "Tap RB, choose Back Two",
    ]);
    expect(steps.map((s) => stepText(s, "espn"))[0]).toBe("Move Catch Two to FLEX");
    expect(follow(SEATS, steps).map((s) => s.player?.name)).toEqual([
      "Back Two",
      "Catch One",
      "Catch Two",
    ]);
  });

  it("fills an empty spot, and says nobody is there", () => {
    const seats = [{ slot: "RB", player: null }];
    const view = lineup(seats, {
      holes: [{ slot: "RB", player: null, reason: "empty", fix: swap(RB1, null) }],
    });
    expect(planLineup(view)).toEqual([{ slot: "RB", player: RB1, out: null }]);
  });

  it("never moves a player whose game has started, and says who starts and sits", () => {
    const seats = [SEATS[0]!, SEATS[1]!, { slot: "FLEX", player: { ...RB2, locked: true } }];
    const steps = planLineup(lineup(seats, { changes: [swap(WR2, RB1)] }));
    expect(steps.map((s) => stepText(s, "sleeper"))).toEqual(["Start Catch Two, sit Back One"]);
  });

  it("can be followed one by one on made-up lineups", () => {
    let seed = 7;
    const roll = (n: number): number => {
      seed = (seed * 48271) % 2147483647;
      return seed % n;
    };
    const slots = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "FLEX", "SUPER_FLEX"];
    const positions = ["QB", "RB", "WR", "TE"];
    let made = 0;
    for (let round = 0; round < 500; round += 1) {
      const pool = Array.from({ length: 24 }, (_, i) =>
        player(`P${i}`, positions[roll(positions.length)] as string),
      );
      const bench = new Set(pool);
      const take = (slot: string): LineupPlayerOut | null => {
        const fit = [...bench].filter((p) => slotTakes(slot, p.position));
        const picked = fit[roll(fit.length + 1)] ?? null;
        if (picked !== null) bench.delete(picked);
        return picked;
      };
      const seats = slots.map((slot) => ({ slot, player: take(slot) }));
      // Changes that can be made: each a bench player into a spot, then one other spot
      // may hand its player on to the spot just left, as a chain does.
      const after = seats.map((s) => ({ ...s }));
      const changes: ReturnType<typeof swap>[] = [];
      for (let k = 0; k < 3; k += 1) {
        const at = after[roll(after.length)]!;
        const start = [...bench].find((p) => slotTakes(at.slot, p.position));
        const taken = changes.some((c) => c.start === at.player);
        if (start === undefined || at.player === null || taken) continue;
        bench.delete(start);
        changes.push(swap(start, at.player));
        at.player = start;
      }
      const starts = new Set(changes.map((c) => c.start));
      const sits = changes.map((c) => c.sit).filter((p) => p !== null);
      if (sits.some((p) => starts.has(p))) continue;
      const steps = planLineup(lineup(seats, { changes: changes.sort(() => roll(3) - 1) }));
      const end = follow(seats, steps).map((s) => s.player?.playerId);
      for (const c of changes) expect(end).toContain(c.start.playerId);
      for (const p of sits) expect(end).not.toContain(p.playerId);
      made += changes.length;
    }
    expect(made).toBeGreaterThan(600);
  });
});

describe("what the lineup says afterwards", () => {
  const view = lineup(SEATS, { changes: [swap(WR2, RB1)] });
  const steps = planLineup(view);
  const before = seating(view);
  const lines = (now: LineupOut, done = new Set<string>(), at = NOW) =>
    lineupLines(steps, "sleeper", { lineup: now, before, at }, done);
  const words = (
    now: LineupOut,
    looking: "before" | "checking" | "looked" = "looked",
    done = new Set<string>(),
    at = NOW,
  ) =>
    handWords(lines(now, done, at), {
      looking,
      moved: seating(now) !== before,
      more: false,
      platform: "sleeper",
      what: "lineup",
    });
  const half = lineup([SEATS[0]!, SEATS[1]!, { slot: "FLEX", player: WR2 }], {
    changes: [swap(RB2, RB1)],
  });
  const full = lineup([{ slot: "RB", player: RB2 }, SEATS[1]!, { slot: "FLEX", player: WR2 }]);

  it("says nothing before the person leaves, then that no change shows", () => {
    expect(words(view, "before")).toBe("");
    expect(words(view, "checking")).toBe("Checking your lineup…");
    expect(words(view)).toBe("Sleeper doesn't show a change yet.");
  });

  it("counts what is left after one of two, and keeps a tick once seen", () => {
    const done = new Set<string>();
    expect(words(half, "looked", done)).toBe("1 left: Tap RB, choose Back Two.");
    expect(lines(view, done).map((l) => l.state)).toEqual(["done", "todo"]);
  });

  it("is all set once both show", () => {
    expect(lines(full).map((l) => l.state)).toEqual(["done", "done"]);
    expect(words(full)).toBe("All set. Your lineup matches the advice.");
  });

  it("is all set where the person seated the same players another way", () => {
    const other = lineup([{ slot: "RB", player: RB2 }, SEATS[1]!, { slot: "FLEX", player: WR2 }]);
    expect(words({ ...other, setSeats: [...(other.setSeats ?? [])].reverse() })).toBe(
      "All set. Your lineup matches the advice.",
    );
  });

  it("says a different swap changed the lineup, without a word of blame", () => {
    const other = lineup([SEATS[0]!, { slot: "WR", player: WR2 }, SEATS[2]!], {
      changes: [swap(WR1, RB1)],
    });
    expect(words(other)).toBe("Your lineup changed. The new advice is on the page.");
  });

  it("says a move is gone once its game has started", () => {
    const later = Date.parse("2026-12-27T19:00:00Z");
    expect(lines(view, new Set(), later).map((l) => l.state)).toEqual(["gone", "gone"]);
    expect(words(view, "looked", new Set(), later)).toBe(
      "Catch Two's game has started, so that move is gone. " +
        "Back Two's game has started, so that move is gone.",
    );
  });

  it("waits for the next read on ESPN", () => {
    const said = handWords(lines(view), {
      looking: "looked",
      moved: false,
      more: false,
      platform: "espn",
      what: "lineup",
    });
    expect(said).toBe("Checked at the next read.");
  });
});

describe("pickups", () => {
  const add = { playerId: "a", name: "New Man" };
  const drop = { playerId: "d", name: "Old Man" };
  const move = (more: object): Pickup =>
    ({ add, drop, toIr: null, bid: null, addable: "now", ...more }) as unknown as Pickup;
  const team = (...ids: string[]): WaiverAdvice =>
    ({ roster: ids.map((playerId) => ({ playerId })) }) as unknown as WaiverAdvice;

  it("says whom to add, whom to drop and the bid", () => {
    const [line] = pickupLines([move({ bid: 12 })], "sleeper", team("d"), new Set());
    expect(line).toMatchObject({ text: "Add New Man, drop Old Man, bid $12", state: "todo" });
    const ir = move({ drop: null, toIr: { name: "Hurt Man" } });
    expect(pickupLines([ir], "sleeper", team(), new Set())[0]?.text).toBe(
      "Move Hurt Man to IR, then add New Man",
    );
  });

  it("is ticked once the team holds him", () => {
    expect(pickupLines([move({})], "sleeper", team("a"), new Set())[0]?.state).toBe("done");
  });

  it("leaves a claim to waivers", () => {
    const lines = pickupLines([move({ addable: "claim" })], "sleeper", team("d"), new Set());
    expect(lines[0]?.note).toBe("Claim: we'll know when waivers run");
    const said = handWords(lines, {
      looking: "looked",
      moved: false,
      more: false,
      platform: "sleeper",
      what: "team",
    });
    expect(said).toBe("Claim: we'll know when waivers run.");
  });
});
