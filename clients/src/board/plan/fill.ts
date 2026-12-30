/** One tap fills My plan (#3151): what the first six rounds or a practice draft found is put
 * behind what is already there. The plan is read, joined and saved once. */
import type { PlanPlayer, PlanRound, TookOut } from "../../core/api.gen";
import type { PastDraft } from "../../practice/past-list";
import type { Choice, Row } from "../../league/first-rounds";
import { loadPlan, savePlan, type PlanServer } from "./load";
import { CHOICES, MAX_ROUNDS, roundOf, withRound } from "./model";
import { heldOf, type Held } from "./use-plan";

/** Who was found for a round, the first choice first. */
export interface Found {
  readonly round: number;
  readonly players: readonly PlanPlayer[];
}

export interface Joined {
  readonly rounds: PlanRound[];
  readonly added: number;
  /** The rounds that took a name. */
  readonly into: number;
  /** The rounds that had no room for one of the new names. */
  readonly full: number;
}

/** The plan with the found names behind the person's own: up to four a round, none twice in
 * a round, notes untouched, and rounds past `count` left out. */
export function joinFound(
  rounds: readonly PlanRound[],
  found: readonly Found[],
  count: number,
): Joined {
  let next = [...rounds];
  let added = 0;
  let full = 0;
  const into = new Set<number>();
  for (const { round, players } of found) {
    if (round < 1 || round > Math.min(count, MAX_ROUNDS)) continue;
    const mine = roundOf(next, round);
    const held = [...(mine.players ?? [])];
    const ids = new Set(held.map((p) => p.playerId));
    let short = false;
    for (const player of players) {
      if (ids.has(player.playerId)) continue;
      ids.add(player.playerId);
      if (held.length >= CHOICES) {
        short = true;
        continue;
      }
      held.push(player);
      added += 1;
      into.add(round);
    }
    if (short) full += 1;
    next = withRound(next, { ...mine, players: held });
  }
  return { rounds: next, added, into: into.size, full };
}

const many = (n: number, word: string): string => `${n} ${word}${n === 1 ? "" : "s"}`;

export function joinedWords({ added, into, full }: Joined): string {
  const were = full === 0 ? "" : ` ${many(full, "round")} ${full === 1 ? "was" : "were"} full.`;
  if (added === 0) return `Nothing new to add.${were || " Your plan has these already."}`;
  return `Added ${many(added, "player")} to ${many(into, "round")}.${were}`;
}

const planPlayer = (p: TookOut): PlanPlayer => ({
  // The first rounds name a player by Sleeper's bare id; the board by our key.
  playerId: `sleeper:${p.playerId}`,
  name: p.name,
  position: p.position,
  team: p.nflTeam,
});

/** The three of each round as they are shown, a name pressed to narrow them put first. */
export function fromRows(rows: readonly Row[], chosen: readonly Choice[]): readonly Found[] {
  return rows.map(({ round, top }) => {
    const pressed = chosen.find((c) => c.round === round)?.playerId;
    const first = (id: string): number => (id === pressed ? 0 : 1);
    const players = [...top].sort((a, b) => first(a.player.playerId) - first(b.player.playerId));
    return { round, players: players.map((t) => planPlayer(t.player)) };
  });
}

/** Each round's pick of a finished practice draft. */
export function fromPicks(
  picks: readonly {
    readonly round: number;
    readonly playerId: string | null;
    readonly name: string;
    readonly position: string | null;
    readonly nflTeam?: string | null | undefined;
  }[],
): readonly Found[] {
  const rounds = new Map<number, PlanPlayer[]>();
  for (const { round, playerId, name, position, nflTeam } of picks) {
    if (playerId === null || !(round >= 1)) continue;
    const players = rounds.get(round) ?? [];
    players.push({ playerId, name, position, team: nflTeam ?? null });
    rounds.set(round, players);
  }
  return [...rounds].map(([round, players]) => ({ round, players }));
}

/** The same from a draft as this browser kept it, where a pick is written "4.07". */
export const fromPast = (draft: PastDraft): readonly Found[] =>
  fromPicks(draft.team.map((p) => ({ ...p, round: Number.parseInt(p.at, 10) })));

export interface Fill {
  readonly league: string;
  readonly found: readonly Found[];
  /** How many rounds the league drafts. */
  readonly count: number;
  /** The person's spot in the league; 0: not known. */
  readonly spot: number;
}

export type Filled =
  | {
      readonly ok: true;
      readonly joined: Joined;
      /** Puts the plan back as it was; resolves with what to say. */
      readonly undo: () => Promise<string>;
    }
  | { readonly ok: false; readonly message: string };

const NOT_SAVED = "Not saved.";

export async function fillPlan(server: PlanServer, fill: Fill): Promise<Filled> {
  const got = await loadPlan(server, fill.league);
  if (got.kind !== "ok") {
    const why = got.kind === "problem" ? got.message : "Sign in again.";
    return { ok: false, message: `We couldn't read your plan, so nothing was added. ${why}` };
  }
  const before: Held = heldOf(got.value);
  const joined = joinFound(before.rounds ?? [], fill.found, fill.count);
  if (joined.added === 0) return { ok: true, joined, undo: () => Promise.resolve("") };
  const spot = before.spot ?? (fill.spot > 0 ? fill.spot : null);
  const saved = await savePlan(server, fill.league, {
    ...before,
    rounds: joined.rounds,
    spot,
    base: got.value.updatedAt ?? null,
  });
  if (saved.kind !== "ok") {
    const why = saved.kind === "problem" ? saved.message : "Sign in again.";
    return { ok: false, message: `${NOT_SAVED} ${why}` };
  }
  const undo = async (): Promise<string> => {
    const back = await savePlan(server, fill.league, {
      ...before,
      base: saved.value.updatedAt ?? null,
    });
    if (back.kind === "ok") return "Undone.";
    return `${NOT_SAVED} ${back.kind === "problem" ? back.message : "Sign in again."}`;
  };
  return { ok: true, joined, undo };
}
