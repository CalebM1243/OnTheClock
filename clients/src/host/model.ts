/** A draft held in one room: its set-up, its picks and what may be done to them. Pure: the
 * page keeps what these return (`keep.ts`). */

export const SPOTS = ["QB", "RB", "WR", "TE", "FLEX", "K", "DEF", "BN"] as const;
export type Spot = (typeof SPOTS)[number];

export interface Player {
  readonly id: string;
  readonly name: string;
  readonly position: string;
  readonly team: string | null;
}

export interface Setup {
  readonly teams: readonly string[];
  readonly rounds: number;
  readonly snake: boolean;
  readonly lineup: Readonly<Record<Spot, number>>;
  /** Seconds a pick; 0: no clock. */
  readonly seconds: number;
}

export interface Entry {
  readonly player: Player;
  /** Kept from last season: put on the board by hand, not drafted. */
  readonly kept: boolean;
}

export interface Clock {
  /** When the pick's time runs out; null while paused or with no clock. */
  readonly endsAt: number | null;
  /** Milliseconds left while paused. */
  readonly left: number | null;
}

/** A break the host called: when it ends, and whether the pick clock was running. */
export interface Recess {
  readonly until: number;
  readonly ran: boolean;
}

/** What a clock and a break are kept on: a snake draft's picks or an auction. */
export interface Timed {
  readonly clock: Clock;
  readonly recess?: Recess | null;
}

export interface Draft {
  readonly setup: Setup;
  /** By pick number, the first 1. */
  readonly picks: Readonly<Record<string, Entry>>;
  /** Picks that belong to another team than the order gives (traded): team index. */
  readonly owners: Readonly<Record<string, number>>;
  readonly skipped: readonly number[];
  /** Picks drafted, in the order they were entered, for undo. */
  readonly log: readonly number[];
  readonly clock: Clock;
  readonly recess?: Recess | null;
}

export const DEFAULT_LINEUP: Setup["lineup"] = {
  QB: 1,
  RB: 2,
  WR: 2,
  TE: 1,
  FLEX: 1,
  K: 1,
  DEF: 1,
  BN: 6,
};

export const MIN_TEAMS = 4;
export const MAX_TEAMS = 32;
export const MAX_ROUNDS = 30;

export const spotsOf = (lineup: Setup["lineup"]): number =>
  SPOTS.reduce((sum, spot) => sum + lineup[spot], 0);

export const totalPicks = (setup: Setup): number => setup.teams.length * setup.rounds;

export const roundOf = (setup: Setup, pickNo: number): number =>
  Math.ceil(pickNo / setup.teams.length);

/** "1.03": the round, and the place in it. */
export function pickLabel(setup: Setup, pickNo: number): string {
  const round = roundOf(setup, pickNo);
  const place = pickNo - (round - 1) * setup.teams.length;
  return `${round}.${String(place).padStart(2, "0")}`;
}

/** The team whose column a pick stands in (a snake turns round every other round). */
export function columnOf(setup: Setup, pickNo: number): number {
  const teams = setup.teams.length;
  const place = (pickNo - 1) % teams;
  return setup.snake && roundOf(setup, pickNo) % 2 === 0 ? teams - 1 - place : place;
}

/** The pick at a round and column. */
export function pickAt(setup: Setup, round: number, column: number): number {
  const teams = setup.teams.length;
  const place = setup.snake && round % 2 === 0 ? teams - 1 - column : column;
  return (round - 1) * teams + place + 1;
}

/** The team that makes a pick: the column's, unless the pick was traded. */
export const ownerOf = (draft: Draft, pickNo: number): number =>
  draft.owners[pickNo] ?? columnOf(draft.setup, pickNo);

export const teamName = (setup: Setup, team: number): string =>
  setup.teams[team] ?? `Team ${team + 1}`;

/** The picks still to make, in the order they come up: skipped ones after the rest. */
export function queue(draft: Draft, most = 2): number[] {
  const open: number[] = [];
  const skipped = new Set(draft.skipped);
  for (let n = 1; n <= totalPicks(draft.setup) && open.length < most; n += 1) {
    if (draft.picks[n] === undefined && !skipped.has(n)) open.push(n);
  }
  const late = draft.skipped.filter((n) => draft.picks[n] === undefined);
  return [...open, ...late].slice(0, most);
}

export const onClock = (draft: Draft): number | null => queue(draft, 1)[0] ?? null;

/** Who has a player, if anyone, apart from the pick being changed. */
export function takenAt(draft: Draft, playerId: string, except?: number): number | null {
  const found = Object.entries(draft.picks).find(
    ([n, entry]) => entry.player.id === playerId && Number(n) !== except,
  );
  return found === undefined ? null : Number(found[0]);
}

/** A fresh count for the pick now on the clock; a paused clock stays paused. */
export function restart(draft: Draft, now: number): Draft {
  const time = draft.setup.seconds * 1000;
  if (time === 0 || onClock(draft) === null) {
    return { ...draft, clock: { endsAt: null, left: null } };
  }
  const paused = draft.clock.left !== null;
  return {
    ...draft,
    clock: paused ? { endsAt: null, left: time } : { endsAt: now + time, left: null },
  };
}

export function newDraft(setup: Setup, now: number): Draft {
  const draft: Draft = {
    setup,
    picks: {},
    owners: {},
    skipped: [],
    log: [],
    clock: { endsAt: null, left: null },
  };
  return restart(draft, now);
}

const without = <T>(map: Readonly<Record<string, T>>, pickNo: number): Record<string, T> =>
  Object.fromEntries(Object.entries(map).filter(([n]) => Number(n) !== pickNo));

/** Restarts the clock only where the pick on it changed. */
function moved(before: Draft, after: Draft, now: number): Draft {
  return onClock(before) === onClock(after) ? after : restart(after, now);
}

export function enter(
  draft: Draft,
  pickNo: number,
  player: Player,
  kept: boolean,
  now: number,
): Draft {
  // A pick entered ends the break.
  const awake = endBreak(draft, now);
  if (awake !== draft) return enter(awake, pickNo, player, kept, now);
  const log = draft.log.filter((n) => n !== pickNo);
  return moved(
    draft,
    {
      ...draft,
      picks: { ...draft.picks, [pickNo]: { player, kept } },
      skipped: draft.skipped.filter((n) => n !== pickNo),
      log: kept ? log : [...log, pickNo],
    },
    now,
  );
}

export function remove(draft: Draft, pickNo: number, now: number): Draft {
  const picks = without(draft.picks, pickNo);
  return moved(draft, { ...draft, picks, log: draft.log.filter((n) => n !== pickNo) }, now);
}

/** Takes back the pick entered last. */
export function undo(draft: Draft, now: number): Draft {
  const last = draft.log.at(-1);
  return last === undefined ? draft : remove(draft, last, now);
}

export function trade(draft: Draft, pickNo: number, team: number, now: number): Draft {
  const owners =
    team === columnOf(draft.setup, pickNo)
      ? without(draft.owners, pickNo)
      : { ...draft.owners, [pickNo]: team };
  return moved(draft, { ...draft, owners }, now);
}

/** Passes over the pick on the clock; it comes back after the rest. */
export function skip(draft: Draft, now: number): Draft {
  const n = onClock(draft);
  if (n === null) return draft;
  const skipped = [...draft.skipped.filter((other) => other !== n), n];
  return restart({ ...draft, skipped }, now);
}

export function pause<D extends Timed>(draft: D, now: number): D {
  const { endsAt, left } = draft.clock;
  if (left !== null) return { ...draft, clock: { endsAt: now + left, left: null } };
  if (endsAt === null) return draft;
  return { ...draft, clock: { endsAt: null, left: Math.max(0, endsAt - now) } };
}

/** Stops the pick clock for a break of some minutes. */
export function startBreak<D extends Timed>(draft: D, minutes: number, now: number): D {
  const ran = draft.clock.endsAt !== null;
  const held = ran ? pause(draft, now) : draft;
  return { ...held, recess: { until: now + minutes * 60_000, ran } };
}

/** The same draft where no break is on. */
export function endBreak<D extends Timed>(draft: D, now: number): D {
  const recess = draft.recess;
  if (recess === undefined || recess === null) return draft;
  const awake = { ...draft, recess: null };
  return recess.ran && draft.clock.left !== null ? pause(awake, now) : awake;
}

/** "1:30", or null where there is no clock to show. */
export function clockWords(clock: Clock, now: number): string | null {
  const ms = clock.left ?? (clock.endsAt === null ? null : clock.endsAt - now);
  if (ms === null) return null;
  const seconds = Math.max(0, Math.ceil(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
