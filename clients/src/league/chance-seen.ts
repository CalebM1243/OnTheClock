/**
 * How the chance has moved since this device first saw it today (issue #1506). The first
 * chance seen on a day with games is kept on the device with its time, per league and week;
 * later looks are compared with it. Nothing is made up for hours when nobody looked.
 */
import { createContext } from "preact";

import type { LineupOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { seatStage } from "./seat-game";
import type { TabProps } from "./types";

/** Whose lineup it is: `username` is the Sleeper one, `null` on ESPN. */
export interface Whose {
  readonly storage: TextStore;
  readonly platform: TabProps["platform"];
  readonly leagueId: string;
  readonly username: string | null;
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
}

export interface Moved {
  readonly from: number;
  readonly to: number;
  readonly up: boolean;
  /** When `from` was seen: "noon", "11:40 AM". */
  readonly at: string;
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
  return when.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

/** The move from today's first look to `chance`, keeping it as that first look when there
 * is none yet. */
export function movedSince(
  whose: Whose | null,
  lineup: LineupOut,
  chance: number,
  now = Date.now(),
): Moved | null {
  if (whose === null) return null;
  const { storage, platform, leagueId, username } = whose;
  const id = [platform, leagueId, username ?? "", lineup.teamId ?? lineup.team].join("|");
  const day = dayOf(now);
  const all = seenToday(storage, day);
  const first = all[id];
  if (first === undefined || first.week !== lineup.week) {
    if (gameDay(lineup, day)) {
      keep(storage, { ...all, [id]: { week: lineup.week, day, chance, at: now } });
    }
    return null;
  }
  // The percents as shown, so "58% to 61%" always counts as 3.
  const points = Math.round(chance * 100) - Math.round(first.chance * 100);
  if (Math.abs(points) < WORTH_SAYING) return null;
  return { from: first.chance, to: chance, up: points > 0, at: timeWords(first.at) };
}
