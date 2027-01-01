/**
 * Leagues this browser has seen with their season over (#2819), so the first tab is called
 * Off-season on every League page, also after a reload. Kept per league and season: an ESPN
 * league keeps its id next season, a Sleeper league gets a new one. The newest 20; storage
 * that is full or refused changes nothing else.
 */
import { useState } from "preact/hooks";

import { keptEspnLeague, keptEspnLeagues } from "../site/espn-names";
import { chosenLeague, ESPN_CHOICE_KEY } from "./load";
import type { TabProps } from "./types";

const KEY = "ontheclock.league.over.v1";
const KEEP = 20;

type Where = Pick<TabProps, "storage" | "platform">;

/** The league on screen and its season, as one word; `null` while there is none. */
export function onScreen({ storage, platform }: Where): string | null {
  const id =
    platform === "espn"
      ? (storage.getItem(ESPN_CHOICE_KEY) ?? keptEspnLeagues(storage)[0]?.id)
      : chosenLeague(storage, platform)?.leagueId;
  return id ? keyOf({ storage, platform }, id) : null;
}

/** A league and its season, as one word. */
function keyOf({ storage, platform }: Where, id: string): string {
  const season = platform === "espn" ? (keptEspnLeague(storage, id)?.season ?? "") : "";
  return `${platform}:${id}:${season}`;
}

function read(storage: TabProps["storage"]): string[] {
  try {
    const parsed: unknown = JSON.parse(storage.getItem(KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((one) => typeof one === "string") : [];
  } catch {
    return [];
  }
}

function write(storage: TabProps["storage"], value: string): void {
  try {
    storage.setItem(KEY, value);
  } catch {
    // Nowhere to keep it: the tabs say when the season is over, as before.
  }
}

/** Whether this browser was last told that the league on screen is over. */
export function isOver(where: Where): boolean {
  const league = onScreen(where);
  return league !== null && read(where.storage).includes(league);
}

/** Whether this browser was last told that this league is over, on screen or not. */
export function leagueOver(where: Where, id: string): boolean {
  return read(where.storage).includes(keyOf(where, id));
}

/** Keep that a league not on a League page is over (the Draft page's card reads it too). */
export function rememberOver(where: Where, id: string): void {
  keepKey(where.storage, keyOf(where, id), true);
}

function keep(where: Where, over: boolean): void {
  const league = onScreen(where);
  if (league !== null) keepKey(where.storage, league, over);
}

function keepKey(storage: TabProps["storage"], league: string, over: boolean): void {
  const was = read(storage);
  if (was.includes(league) === over) return;
  const rest = was.filter((one) => one !== league);
  write(storage, JSON.stringify(over ? [...rest, league].slice(-KEEP) : rest));
}

/** Whether the league on screen is over, as kept or as this visit was told, and how to tell
 * it. `league`: the league as opened. */
export function useOverSeason(
  where: Where,
  league: string,
): { readonly over: boolean; readonly say: (over: boolean) => void } {
  const [told, setTold] = useState<{ league: string; over: boolean } | null>(null);
  const over = told?.league === league ? told.over : isOver(where);
  return {
    over,
    say: (now) => {
      keep(where, now);
      setTold({ league, over: now });
    },
  };
}
