/**
 * What the room did since the person's last pick: every pick in between, who made it, how
 * far from his usual pick the player went, and whether one position is going fast. Every
 * draft room shows the latest picks; none says "this is what you missed", which is the
 * question a person has when their turn comes round again.
 *
 * Only shown: nothing here changes the advice, a value or an order.
 */
import type { AvailabilityReport, DraftPick, DraftSnapshot } from "./api.gen";
import { bareId } from "./player-id";
import { pickLabel } from "./format";
import { teamChoices } from "./view";

/** Usual picks by bare player id, kept from the reports as they come: a report lists only
 * players still free, so a taken player's number is whatever an earlier report said. */
export type UsualPicks = ReadonlyMap<string, number>;

/** The usual picks with this report's added. The same map comes back when the report says
 * nothing new, so a caller can tell. A number once kept is not replaced: the report in
 * which a player was last listed is the one the person saw. */
export function rememberUsual(kept: UsualPicks, report: AvailabilityReport | null): UsualPicks {
  if (report === null) return kept;
  let out: Map<string, number> | null = null;
  for (const player of report.players) {
    const id = bareId(player.playerId);
    if (kept.has(id) || !Number.isFinite(player.adp) || player.adp <= 0) continue;
    out ??= new Map(kept);
    out.set(id, player.adp);
  }
  return out ?? kept;
}

/** How far from his usual pick a player went. */
export interface PickGap {
  /** "early": before his usual pick (a reach); "late": after it (he fell). */
  readonly kind: "early" | "late";
  /** Whole picks, at least 1. */
  readonly picks: number;
}

export interface SincePick {
  readonly pickNo: number;
  /** "3.07". */
  readonly label: string;
  readonly name: string;
  readonly position: string | null;
  readonly nflTeam: string | null;
  /** Our own key for him (`sleeper:<id>`), which pictures and tags go by. */
  readonly key: string;
  /** The team that took him, as the page names teams. */
  readonly by: string;
  /** His usual pick, when a report listed him before he went. */
  readonly usual: number | null;
  /** Set only when the distance is worth a word. */
  readonly gap: PickGap | null;
}

/** One position going fast among the latest picks. */
export interface PositionRun {
  readonly position: string;
  readonly count: number;
  /** Of how many of the latest picks. */
  readonly of: number;
}

export interface Since {
  /** True when the person has picked: the list is "since your pick"; false: "so far". */
  readonly sincePick: boolean;
  /** Latest first. */
  readonly picks: readonly SincePick[];
  /** Positions taken, most first (ties in the order they were first taken). */
  readonly counts: readonly (readonly [string, number])[];
  readonly run: PositionRun | null;
}

/** A run is looked for among this many of the latest picks, and is this many of one position. */
export const RUN_WINDOW = 5;
export const RUN_COUNT = 3;

/** A distance from the usual pick is said from half a round on, and only when it is also
 * a fifth of the usual pick: late in a draft a dozen picks either way is ordinary. */
export function gapOf(pickNo: number, usual: number | null, teams: number): PickGap | null {
  if (usual === null || !Number.isFinite(usual) || usual <= 0 || teams < 1) return null;
  const distance = Math.round(usual - pickNo);
  const size = Math.abs(distance);
  if (size < Math.max(1, Math.ceil(teams / 2)) || size < usual * 0.2) return null;
  return { kind: distance > 0 ? "early" : "late", picks: size };
}

/** The position going fast among the latest picks (given latest first), if one is. */
export function runOf(
  latestFirst: readonly { readonly position: string | null }[],
): PositionRun | null {
  const window = latestFirst.slice(0, RUN_WINDOW);
  const counts = new Map<string, number>();
  for (const pick of window) {
    if (pick.position !== null) counts.set(pick.position, (counts.get(pick.position) ?? 0) + 1);
  }
  let best: PositionRun | null = null;
  for (const [position, count] of counts) {
    if (count >= RUN_COUNT && (best === null || count > best.count)) {
      best = { position, count, of: window.length };
    }
  }
  return best;
}

function countsOf(oldestFirst: readonly SincePick[]): (readonly [string, number])[] {
  const counts = new Map<string, number>();
  for (const pick of oldestFirst) {
    if (pick.position !== null) counts.set(pick.position, (counts.get(pick.position) ?? 0) + 1);
  }
  // A stable sort: ties stay in the order the positions were first taken.
  return [...counts].sort((a, b) => b[1] - a[1]);
}

/** The picks since the person's last one (all of them before their first), latest first.
 * Null when no draft is under way, in an auction (no turns to be away for), or when the
 * page doesn't know which team is the person's. Keepers are not picks anyone made tonight. */
export function sincePicks(
  snapshot: DraftSnapshot,
  slot: number | null,
  usual: UsualPicks,
): Since | null {
  if (snapshot.status !== "drafting" && snapshot.status !== "paused") return null;
  const { settings, slotToManagerId } = snapshot.context;
  if (settings.draftType === "auction" || slot === null) return null;
  const me = slotToManagerId[String(slot)];
  if (me === undefined) return null;
  const made = snapshot.picks.filter((pick) => !pick.isKeeper).sort((a, b) => a.pickNo - b.pickNo);
  const mine = (pick: DraftPick) => pick.manager.platformId === me;
  let from = 0;
  for (let i = made.length - 1; i >= 0; i -= 1) {
    const pick = made[i];
    if (pick !== undefined && mine(pick)) {
      from = i + 1;
      break;
    }
  }
  const named = new Map(teamChoices(snapshot).map((team) => [team.slot, team.name]));
  const picks = made.slice(from).map((pick): SincePick => {
    const known = usual.get(bareId(pick.player.playerKey)) ?? null;
    const owner = pick.manager.draftSlot ?? pick.draftSlot;
    return {
      pickNo: pick.pickNo,
      label: pickLabel(pick.pickNo, settings.teams),
      name: pick.player.name,
      position: pick.player.position,
      nflTeam: pick.player.nflTeam,
      key: pick.player.playerKey,
      by: named.get(owner) ?? `Team ${owner}`,
      usual: known,
      gap: gapOf(pick.pickNo, known, settings.teams),
    };
  });
  const latestFirst = [...picks].reverse();
  return {
    sincePick: made.some(mine),
    picks: latestFirst,
    counts: countsOf(picks),
    run: runOf(latestFirst),
  };
}

/** The few words beside "Just taken": "8 since your pick", with a run in front ("RB run").
 * "" when there is nothing to open. */
export function sinceWords(since: Since | null): string {
  if (since === null || since.picks.length === 0) return "";
  const count = `${since.picks.length} ${since.sincePick ? "since your pick" : "so far"}`;
  return since.run === null ? count : `${since.run.position} run · ${count}`;
}

/** "3 of the last 5 picks were running backs" would need every position's plural; the
 * letters are what the rest of the panel uses. */
export function runWords(run: PositionRun): string {
  return `${run.count} of the last ${run.of} picks were ${run.position}s`;
}

/** "12 picks early" / "1 pick late". */
export function gapWords(gap: PickGap): string {
  return `${gap.picks} ${gap.picks === 1 ? "pick" : "picks"} ${gap.kind}`;
}
