/**
 * What the "This week" tab lists, worked out from the two answers the page already reads
 * (the lineup and the waiver advice). No new advice and no server call: this only orders
 * and words what those two tabs say, and leaves out what would undo a lineup change.
 *
 * Order: lineup holes, then lineup changes, then at most 3 waiver moves, then the defense
 * to stream. Within a group the server's order is kept. A hole only a listed pickup can fill
 * is one job with it: the pickup's row stands in the hole's place.
 */
import { afterDrops, ONE_MORE_SPOT } from "./after-drops";
import { DEFENDER_HOLE, DEFENDER_SLOTS } from "../core/idp";
import { NO_ONE_THERE, coverMoves, coverTexts, seatName } from "./cover";
import type {
  LineupHoleOut,
  LineupOut,
  LineupSwapOut,
  OverRosterOut,
  WaiverAdvice,
  WaiverMove,
} from "../core/api.gen";
import type { LoadedLineup } from "./lineup-load";
import { outcomeOf } from "./guillotine-week";
import type { Loaded } from "./load";
import {
  goalOf,
  holeMove,
  lineupMove,
  pickupMove,
  streamMove,
  type Goal,
  type Move,
  type Side,
} from "./move-row";

/** At most this many waiver moves are listed; the rest are on the Waivers tab. */
export const MAX_PICKUPS = 3;

/** One thing to do: the move as its own tab shows it, and which tab that is. */
export interface Job extends Move {
  readonly key: string;
  /** The tab it came from: tapping the row opens it. */
  readonly from: "lineup" | "waivers";
  /** Nothing can be done about it yet: he can't be added today. */
  readonly later?: boolean;
  /** The empty lineup spot this pickup is for ("QB"): one row for both. */
  readonly fills?: string;
}

/** The waiver rows, and what was left off them. */
export interface Pickups {
  readonly pickups: readonly Job[];
  /** Pickups not listed here because one would drop a player a lineup change starts. */
  readonly leftOut: number;
  /** Pickups past the three listed. */
  readonly more: number;
}

function holeJob(hole: LineupHoleOut, i: number, cover: string, goal: Goal): Job {
  const move = holeMove(hole, goal);
  const none = DEFENDER_SLOTS.includes(hole.slot)
    ? DEFENDER_HOLE
    : `${NO_ONE_THERE}${cover === "" ? "" : ` ${cover}`}`;
  return {
    ...move,
    notes: hole.fix === null ? [none] : move.notes,
    key: `hole-${hole.slot}-${i}`,
    from: "lineup",
  };
}

const changeJob = (swap: LineupSwapOut, goal: Goal): Job => ({
  ...lineupMove(swap, goal),
  key: `change-${swap.start?.playerId}-${swap.sit?.playerId}`,
  from: "lineup",
});

/** Every player a lineup change starts or moves: a pickup must not drop one of them. */
function keptByLineup(lineup: LineupOut): Set<string> {
  const swaps = [
    ...lineup.changes,
    ...lineup.holes.flatMap((h) => (h.fix === null ? [] : [h.fix])),
  ];
  return new Set(
    swaps.flatMap((swap) =>
      [swap.start, ...swap.moves.map((move) => move.player)].flatMap((p) =>
        p === null ? [] : [p.playerId],
      ),
    ),
  );
}

/** A knocked-out team, or a league that is over, has no pickups to make. */
function isOver(advice: WaiverAdvice): boolean {
  return advice.guillotine?.youAreOut === true || advice.guillotine?.over === true;
}

/** The players to take out of IR, before any pickup: nobody can be added until it is done. */
export function irJobs(advice: WaiverAdvice): Job[] {
  if (isOver(advice)) return [];
  return (advice.irReturns ?? []).map((back) => {
    const dropHim = back.drop?.playerId === back.player.playerId;
    const room: Side | null = back.noRoom
      ? { text: "Your roster is full: choose who goes yourself", player: null, note: null }
      : back.toIr !== null
        ? { text: `Move ${back.toIr.name} to IR to make room`, player: back.toIr, note: null }
        : back.drop !== null && !dropHim
          ? { text: `Drop ${back.drop.name} to make room`, player: back.drop, note: null }
          : advice.overRoster && !dropHim
            ? { text: ONE_MORE_SPOT, player: null, note: null }
            : null;
    const { name } = back.player;
    return {
      key: `ir-${back.player.playerId}`,
      first: {
        text: dropHim ? `Drop ${name}` : `Move ${name} out of IR`,
        player: back.player,
        note: null,
      },
      second: room,
      points: null,
      span: null,
      tags: [],
      before: null,
      notes: [
        advice.addsOff === true
          ? "He may not stay in IR"
          : "You can't add anyone until this is done",
      ],
      from: "waivers" as const,
    };
  });
}

/** Whether the lineup has anything to change: a hole nobody can fill is not a change. */
export function hasChange(lineup: LineupOut): boolean {
  return changeCount(lineup) > 0;
}

/** How many lineup changes there are to make: the swaps, and the holes that have a fix. */
export function changeCount(lineup: LineupOut): number {
  return lineup.changes.length + lineup.holes.filter((hole) => hole.fix !== null).length;
}

/** The lineup's jobs. Nothing for a knocked-out team (no seats): its tab says why. */
export function lineupJobs(lineup: LineupOut, advice: WaiverAdvice | null = null): Job[] {
  if (lineup.best.length === 0) return [];
  const covers = coverTexts(lineup.holes, advice);
  const goal = goalOf(lineup);
  return [
    ...lineup.holes.map((hole, i) => holeJob(hole, i, covers[i] ?? "", goal)),
    ...lineup.changes.map((swap) => changeJob(swap, goal)),
  ];
}

/** The pickups, worked out apart from the lineup: one that would drop a player a listed
 * lineup change starts is left out and counted. Without a lineup answer, none is left out. */
export function pickupJobs(
  advice: WaiverAdvice,
  lineup: LineupOut | null,
  now = Date.now(),
): Pickups {
  if (isOver(advice)) return { pickups: [], leftOut: 0, more: 0 };
  const kept = lineup === null ? new Set<string>() : keptByLineup(lineup);
  const clashes = (drop: { readonly playerId: string } | null): boolean =>
    drop !== null && kept.has(drop.playerId);
  const listed: WaiverMove[] = [];
  let leftOut = 0;
  let more = 0;
  for (const move of advice.moves) {
    if (clashes(move.drop)) leftOut += 1;
    else if (listed.length >= MAX_PICKUPS) more += 1;
    else if (!waitsOnlyForListed(move, listed)) leftOut += 1;
    else listed.push(move);
  }
  // A server from before the stream sends no betting lines: no defense swap then.
  const streams = advice.linesAt ? advice.streams : [];
  const stream = streams.find((s) => !clashes(s.drop));
  if (streams.length > 0 && stream === undefined) leftOut += 1;
  return {
    pickups: [
      ...listed.map((move) => ({
        ...pickupMove(move, advice, now),
        key: `add-${move.add.playerId}`,
        from: "waivers" as const,
        later: move.addable === "no",
      })),
      ...(stream === undefined
        ? []
        : [
            {
              ...streamMove(stream),
              key: `stream-${stream.add.playerId}`,
              from: "waivers" as const,
              later: stream.addable === "no",
            },
          ]),
    ],
    leftOut,
    more,
  };
}

/** A pickup that only makes sense after another is listed only below the ones it waits
 * for, so nobody drops a player (their only quarterback) for an add that isn't made yet. */
function waitsOnlyForListed(move: WaiverMove, listed: readonly WaiverMove[]): boolean {
  const after = (move as { readonly after?: WaiverMove["after"] }).after ?? [];
  return after.every((player) => listed.some((l) => l.add.playerId === player.playerId));
}

export const LEAGUE_OVER = "This league is over, so there are no more moves to make.";

/** "Nothing to do" is only true when both answers are in, the set lineup is known, no
 * move is held back by locked players, and nothing is listed. */
export function nothingToDo(
  lineup: LineupOut | null,
  advice: WaiverAdvice | null,
  rows: number,
): boolean {
  if (lineup === null || advice === null || rows > 0 || overFrom(lineup, advice)) return false;
  const quiet = lineup.best.length > 0 && lineup.startersKnown;
  return quiet && advice.lockHold === "" && advice.guillotine?.over !== true;
}

/** A team over the league's limit. Both answers carry it; one that names someone is used. */
export function overFrom(
  ...answers: readonly ({ readonly overRoster?: OverRosterOut } | null)[]
): OverRosterOut | null {
  const found = answers.flatMap((a) => (a?.overRoster ? [a.overRoster] : []));
  return found.find((o) => o.drop.length > 0) ?? found[0] ?? null;
}

const weekOf = (mine: LineupOut | null, theirs: WaiverAdvice | null): number | undefined =>
  (mine ?? theirs)?.week;

/** Had the lowest score with nobody left to play: there is no roster left to add to. */
const hadLowest = (mine: LineupOut | null): boolean =>
  mine?.survive ? outcomeOf(mine.survive) === "lowest" : false;

/** Each hole only a listed pickup can fill, and that pickup, as one job in the hole's place:
 * the pickup's own row with the spot it fills. `coverMoves` says who fits, so Lineup names the
 * same player. A pickup that has to wait for another one stays where it is, below that one. */
export function joinPickups(
  jobs: readonly Job[],
  picked: Pickups,
  lineup: LineupOut,
  advice: WaiverAdvice,
): { readonly jobs: readonly Job[]; readonly picked: Pickups } {
  if (jobs.length === 0) return { jobs, picked };
  const rows = [...jobs];
  const moved = new Set<string>();
  coverMoves(lineup.holes, advice).forEach((move, i) => {
    const job = picked.pickups.find((row) => row.key === `add-${move?.add.playerId}`);
    const hole = lineup.holes[i];
    if (move === null || job === undefined || hole === undefined) return;
    if (DEFENDER_SLOTS.includes(hole.slot)) return;
    const after = (move as { readonly after?: WaiverMove["after"] }).after ?? [];
    if (!after.every((player) => moved.has(`add-${player.playerId}`))) return;
    const spot = seatName(hole.slot);
    const then =
      move.addable === "claim" ? " once the claim goes through." : ". Start him after you add him.";
    rows[i] = {
      ...job,
      fills: spot,
      notes: [`Fills your ${spot} spot${then}`, ...job.notes],
    };
    moved.add(job.key);
  });
  const pickups = picked.pickups.filter((row) => !moved.has(row.key));
  return { jobs: rows, picked: { ...picked, pickups } };
}

/** How many of the listed jobs can be done: a spot nobody can fill is no change by itself,
 * and neither is a pickup who can't be added today. */
function doable(
  ir: readonly Job[],
  jobs: readonly Job[],
  changes: number,
  picked: Pickups | null,
): number {
  const adds = (picked?.pickups ?? []).filter((job) => job.later !== true).length;
  return ir.length + (jobs.length === 0 ? 0 : changes) + adds;
}

/** What was answered, the pickups as they stand once a team is back within its limit. */
function answersOf(lineup: LoadedLineup | null, advice: Loaded | null) {
  const mine = lineup?.kind === "ok" ? lineup.lineup : null;
  const read = advice?.kind === "ok" ? advice.advice : null;
  const over = overFrom(mine, read);
  const theirs = read === null ? null : afterDrops(read, over);
  return { mine, theirs, over };
}

/** What the two answers come to, so far. */
export function workOut(lineup: LoadedLineup | null, advice: Loaded | null) {
  const { mine, theirs, over } = answersOf(lineup, advice);
  const lost = hadLowest(mine);
  const ir = theirs === null || lost ? [] : irJobs(theirs);
  // A pickup is checked against the lineup changes, so it waits for the lineup's answer.
  const all = theirs !== null && lineup !== null && !lost ? pickupJobs(theirs, mine) : null;
  const changes = mine === null ? 0 : changeCount(mine);
  const { jobs, picked } = rowsOf(mine, theirs, all);
  return {
    mine,
    theirs,
    over,
    picked,
    /** A pickup is listed, under its own heading or for an empty spot. */
    adds: all !== null && all.pickups.length > 0,
    changes,
    todo: doable(ir, jobs, changes, all),
    ir,
    jobs,
    count: ir.length + jobs.length + (picked?.pickups.length ?? 0),
    week: weekOf(mine, theirs),
    waiting: theirs !== null && lineup === null,
  };
}

/** The lineup's rows and the pickups under them. */
function rowsOf(
  mine: LineupOut | null,
  theirs: WaiverAdvice | null,
  picked: Pickups | null,
): { readonly jobs: readonly Job[]; readonly picked: Pickups | null } {
  if (mine === null) return { jobs: [], picked };
  const jobs = lineupJobs(mine, theirs);
  if (picked === null || theirs === null) return { jobs, picked };
  return joinPickups(jobs, picked, mine, theirs);
}

export type Work = ReturnType<typeof workOut>;
