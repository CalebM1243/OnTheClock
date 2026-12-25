// @vitest-environment node
/** 42 made-up superflex teams, read after every pick (#1672, #1694). Each `open` in the
 * fixture is what the server's own `engine/lineup.py` answered for that board. */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import type { DraftSnapshot, Position, RosterEntry, TeamState } from "../src/core/api.gen";
import { slotName } from "../src/core/format";
import { openNow, teamSheet } from "../src/core/my-team";

interface Made {
  readonly slots: Record<string, number>;
  readonly picks: readonly Position[];
  /** What each player went for; null in a snake draft. */
  readonly costs: readonly number[] | null;
  readonly open: readonly Record<string, number>[];
}

const teams = JSON.parse(
  readFileSync(fileURLToPath(new URL("fixtures/superflex-teams.json", import.meta.url)), "utf8"),
) as Made[];

function boardsOf(made: Made) {
  const context = {
    roster: { slots: made.slots, reserveSlots: 0, positionLimits: {} },
    settings: {
      teams: 10,
      rounds: made.picks.length,
      draftType: made.costs === null ? "snake" : "auction",
    },
    tradedPicks: [],
    slotToManagerId: {},
  };
  const snapshot = { context } as unknown as DraftSnapshot;
  const entries = made.picks.map(
    (position, i) =>
      ({
        auctionAmount: made.costs?.[i] ?? null,
        isKeeper: false,
        pickNo: i + 1,
        player: { name: `Player ${i + 1}`, position },
      }) as unknown as RosterEntry,
  );
  return made.open.map((open, n) => ({
    snapshot,
    team: { entries: entries.slice(0, n), openSlots: open } as unknown as TeamState,
    open,
  }));
}

describe("42 superflex teams, after every pick", () => {
  it("is all 42, snake and auction", () => {
    expect(teams).toHaveLength(42);
    expect(teams.filter((t) => t.costs !== null)).toHaveLength(14);
  });

  it.each(teams.map((made, i) => [i + 1, made] as const))("team %i", (_no, made) => {
    for (const { snapshot, team, open } of boardsOf(made)) {
      const sheet = teamSheet(snapshot, team);
      expect(sheet.byPosition).toBeFalsy();
      // Nobody is lost or shown twice.
      const shown = [...sheet.rows, ...sheet.bench].flatMap((r) => (r.name ? [r.name] : []));
      expect(shown.sort()).toEqual(team.entries.map((e) => e.player.name).sort());
      // The open spots are the server's, on the list and in "Need ...".
      const counted: Record<string, number> = {};
      for (const row of sheet.rows) if (!row.name) counted[row.slot] = (counted[row.slot] ?? 0) + 1;
      const starters = Object.entries(open).filter(([slot, n]) => slot !== "BN" && n > 0);
      expect(counted).toEqual(Object.fromEntries(starters.map(([s, n]) => [slotName(s), n])));
      expect(openNow(snapshot, team)).toEqual(open);
      // No quarterback sits while someone else holds a superflex spot.
      const spare = sheet.bench.filter((r) => r.position === "QB");
      const other = sheet.rows.some(
        (r) => r.slot === slotName("SUPER_FLEX") && r.name && r.position !== "QB",
      );
      expect(other && spare.length > 0).toBe(false);
    }
  });
});
