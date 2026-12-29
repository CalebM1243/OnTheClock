/** The plan against a draft in progress: this round's players, who took which, and the first
 * still free; then the next round's. */
import type { DraftSnapshot, PlanPlayer, PlanRound } from "../../core/api.gen";
import type { TeamChoice } from "../../core/view";

export interface NowPlayer {
  readonly player: PlanPlayer;
  /** "you", the team that took him, or `null` while he is free. */
  readonly takenBy: string | null;
  /** The first one still free. */
  readonly next: boolean;
}

export interface NowRound {
  readonly round: number;
  readonly note: string;
  readonly players: readonly NowPlayer[];
}

function takers(
  snapshot: DraftSnapshot,
  mine: string | undefined,
  names: readonly TeamChoice[],
): ReadonlyMap<string, string> {
  const slots = Object.entries(snapshot.context.slotToManagerId);
  const out = new Map<string, string>();
  for (const team of snapshot.teams) {
    const slot = Number(slots.find(([, manager]) => manager === team.managerId)?.[0]);
    const name = names.find((n) => n.slot === slot)?.name ?? "another team";
    const by = team.managerId === mine ? "you" : name;
    for (const entry of team.entries) out.set(entry.player.playerKey, by);
  }
  return out;
}

/** The round the person's next pick is in: the one on the clock, or the one after when
 * they have picked in it. */
export function nowRound(snapshot: DraftSnapshot, slot: number | null): number {
  const teams = snapshot.context.settings.teams;
  const round = Math.floor(snapshot.picksMade / teams) + 1;
  const mine = snapshot.context.slotToManagerId[String(slot)];
  const picked = snapshot.teams
    .find((t) => t.managerId === mine)
    ?.entries.some(
      (e) => !e.isKeeper && e.pickNo !== null && Math.ceil(e.pickNo / teams) === round,
    );
  return picked === true ? round + 1 : round;
}

/** This round of the plan and the next one; only those with something in them. */
export function planNow(
  rounds: readonly PlanRound[],
  snapshot: DraftSnapshot,
  slot: number | null,
  names: readonly TeamChoice[],
): readonly NowRound[] {
  const by = takers(snapshot, snapshot.context.slotToManagerId[String(slot)], names);
  const at = nowRound(snapshot, slot);
  return rounds
    .filter((r) => r.round === at || r.round === at + 1)
    .map((r) => {
      const players = r.players ?? [];
      const free = players.find((p) => !by.has(p.playerId));
      return {
        round: r.round,
        note: r.note ?? "",
        players: players.map((player) => ({
          player,
          takenBy: by.get(player.playerId) ?? null,
          next: player === free,
        })),
      };
    });
}
