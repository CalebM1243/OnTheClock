/**
 * How the chance has moved since this device first saw it today (issue #1506). The first
 * chance seen on a day with games is kept on the device with its time, per league and week;
 * later looks are compared with it. Nothing is made up for hours when nobody looked.
 */
import { createContext } from "preact";

import type { LineupOut } from "../core/api.gen";
import { clock } from "../core/clock";
import type { TextStore } from "../dashboard/remembered";
import { seatStage } from "./seat-game";
import type { LeagueFetch } from "./load";
import type { TabProps } from "./types";

/** Whose lineup it is: `username` is the Sleeper one, `null` on ESPN. */
export interface Whose {
  readonly storage: TextStore;
  readonly platform: TabProps["platform"];
  readonly leagueId: string;
  readonly username: string | null;
  /** How to ask the server for the line it kept; only This week's card offers it. */
  readonly read?: {
    readonly fetch: LeagueFetch;
    readonly serverUrl: string;
    readonly token: string;
  };
}

/** Whose chance the matchup card shows; `null` keeps and compares nothing. */
export const ChanceContext = createContext<Whose | null>(null);

/** Cleared with the saved league (site/saved-league.ts). */
export const CHANCE_KEY = "ontheclock.league.chance.v1";
/** Smaller moves than this, in points of a percent, are not worth saying. */
export const WORTH_SAYING = 3;
/** A night game that ends after midnight still belongs to its day. */
const NIGHT_MS = 4 * 60 * 60 * 1000;

interface Seen {
  readonly week: number;
  readonly day: string;
  readonly chance: number;
  readonly at: number;
  /** Everyone's points then, for who has scored since; none in a look kept before this, and
   * no `theirs` when their score was not known. */
  readonly points?: Readonly<Record<string, number>>;
  readonly theirs?: number;
  /** The later looks of the day, oldest first (see {@link looksToday}). */
  readonly looks?: readonly Look[];
}

/** One look at the page: when, and the chance it showed. */
export type Look = readonly [at: number, chance: number];
/** Looks closer together than this are one look. */
export const LOOK_EVERY_MS = 25_000;
/** Longer than this between two looks, and nobody was looking: the line breaks there. */
export const AWAY_MS = 10 * 60 * 1000;
/** The most looks kept for a day; past it the older half is thinned. */
export const MOST_LOOKS = 240;

/** Who moved it most: your best scorer since then when it went up, their team when down. */
export interface Scorer {
  /** Him, when it is a player of yours; their team has none. */
  readonly player?: {
    readonly playerId: string;
    readonly position: string | null;
    readonly team: string | null;
  };
  readonly name: string;
  readonly by: number;
}

export interface Moved {
  readonly from: number;
  readonly to: number;
  readonly up: boolean;
  /** When `from` was seen: "noon", "11:40 AM". */
  readonly at: string;
  readonly who: Scorer | null;
}

const dayOf = (at: number): string => new Date(at - NIGHT_MS).toDateString();

const isSeen = (value: unknown): value is Seen => {
  const seen = value as Partial<Seen> | null;
  return (
    typeof seen?.chance === "number" &&
    typeof seen.at === "number" &&
    typeof seen.day === "string" &&
    typeof seen.week === "number"
  );
};

/** Today's first looks by league. Damaged, blocked or old ones count as none. */
function seenToday(storage: TextStore, day: string): Record<string, Seen> {
  try {
    const all: unknown = JSON.parse(storage.getItem(CHANCE_KEY) || "{}");
    const today = Object.entries(all ?? {}).filter(([, seen]) => isSeen(seen) && seen.day === day);
    return Object.fromEntries(today);
  } catch {
    return {};
  }
}

function keep(storage: TextStore, all: Readonly<Record<string, Seen>>): void {
  try {
    storage.setItem(CHANCE_KEY, JSON.stringify(all));
  } catch {
    // Full or blocked storage: the card says nothing of a move.
  }
}

/** A player of mine has a game today: one still to start, or one under way. */
function gameDay(lineup: LineupOut, day: string): boolean {
  return lineup.best.some(({ player }) => {
    if (player === null) return false;
    if (typeof player.kickoff === "string") return dayOf(Date.parse(player.kickoff)) === day;
    const stage = seatStage(player);
    return stage === "playing" || stage === "locked";
  });
}

function timeWords(at: number): string {
  const when = new Date(at);
  if (when.getHours() === 12 && when.getMinutes() === 0) return "noon";
  return clock(when);
}

/** What each starter has scored, by his id. */
const pointsOf = (lineup: LineupOut): Record<string, number> =>
  Object.fromEntries(
    lineup.best.flatMap(({ player }) =>
      player === null ? [] : [[player.playerId, player.scored ?? 0] as const],
    ),
  );

/** Less than this since then is not worth a name. */
const WORTH_NAMING = 1;

function scorerSince(seen: Seen, lineup: LineupOut, up: boolean): Scorer | null {
  const theirs = lineup.live?.opponentPoints ?? null;
  const gains: Scorer[] = up
    ? lineup.best.flatMap(({ player }) => {
        const before = player === null ? undefined : seen.points?.[player.playerId];
        return player === null || before === undefined
          ? []
          : [{ name: player.name, player, by: (player.scored ?? 0) - before }];
      })
    : lineup.opponent === null || theirs === null || seen.theirs === undefined
      ? []
      : [{ name: lineup.opponent, by: theirs - seen.theirs }];
  const best = gains.sort((a, b) => b.by - a.by)[0];
  return best === undefined || best.by < WORTH_NAMING ? null : best;
}

const whoseId = ({ platform, leagueId, username }: Whose, lineup: LineupOut): string =>
  [platform, leagueId, username ?? "", lineup.teamId ?? lineup.team].join("|");

const shown = (chance: number): number => Math.round(chance * 100);

const isLook = (value: unknown): value is Look =>
  Array.isArray(value) && typeof value[0] === "number" && typeof value[1] === "number";

/** `looks` with one more at `at`. A look right after the last one is the same look, and a
 * chance that hasn't moved since the look before stretches the last one instead of adding
 * to the list, so a quiet hour costs two looks and not a hundred. */
export function withLook(looks: readonly Look[], at: number, chance: number): readonly Look[] {
  const last = looks.at(-1);
  const before = looks.at(-2);
  if (last === undefined) return [[at, chance]];
  if (at - last[0] < LOOK_EVERY_MS) return looks;
  const flat =
    before !== undefined &&
    at - last[0] < AWAY_MS &&
    shown(last[1]) === shown(chance) &&
    shown(before[1]) === shown(chance);
  const next: Look[] = [...(flat ? looks.slice(0, -1) : looks), [at, chance]];
  if (next.length <= MOST_LOOKS) return next;
  // Every other look of the older half goes; the first look and the newer half stay whole.
  const half = Math.floor(next.length / 2);
  return next.filter((_, index) => index === 0 || index >= half || index % 2 === 0);
}

/** Every look at the chance today, oldest first, with this one added when the answer is
 * `fresh` and `chance` is known. Nothing before {@link movedSince} has kept a first look, or
 * for another week. Hours when nobody looked have no looks: nothing is made up for them. */
export function looksToday(
  whose: Whose | null,
  lineup: LineupOut,
  chance: number | null,
  now = Date.now(),
  fresh = true,
): readonly Look[] {
  if (whose === null) return [];
  const id = whoseId(whose, lineup);
  const all = seenToday(whose.storage, dayOf(now));
  const first = all[id];
  if (first === undefined || first.week !== lineup.week) return [];
  const kept = Array.isArray(first.looks) ? first.looks.filter(isLook) : [];
  const looks: readonly Look[] = [[first.at, first.chance], ...kept];
  if (chance === null || !fresh) return looks;
  const next = withLook(looks, now, chance);
  if (next !== looks) keep(whose.storage, { ...all, [id]: { ...first, looks: next.slice(1) } });
  return next;
}

/** The move from today's first look to `chance`, keeping it as that first look when there
 * is none yet. */
export function movedSince(
  whose: Whose | null,
  lineup: LineupOut,
  chance: number,
  now = Date.now(),
  fresh = true,
): Moved | null {
  if (whose === null) return null;
  const { storage } = whose;
  const id = whoseId(whose, lineup);
  const day = dayOf(now);
  const all = seenToday(storage, day);
  const first = all[id];
  if (first === undefined || first.week !== lineup.week) {
    if (fresh && gameDay(lineup, day)) {
      const points = pointsOf(lineup);
      // Before the first game nobody has a point; once games are on, their score may be unknown.
      const theirs = lineup.live ? lineup.live.opponentPoints : 0;
      const seen: Seen = {
        ...{ week: lineup.week, day, chance, at: now, points },
        ...(theirs === null ? {} : { theirs }),
      };
      keep(storage, { ...all, [id]: seen });
    }
    return null;
  }
  // The percents as shown, so "58% to 61%" always counts as 3.
  const points = Math.round(chance * 100) - Math.round(first.chance * 100);
  if (Math.abs(points) < WORTH_SAYING) return null;
  const up = points > 0;
  const who = scorerSince(first, lineup, up);
  return { from: first.chance, to: chance, up, at: timeWords(first.at), who };
}
