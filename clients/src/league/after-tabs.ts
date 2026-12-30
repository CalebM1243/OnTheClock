/**
 * The row of tabs once a league's season is over (#3175): Recap, Standings and History in
 * place of Lineup, Waivers and Trades, which have nothing until the next season. Never under
 * a thumb: what this device kept decides when the League page opens, the league changes or
 * the page wakes; what a visit learns is kept for the next.
 */
import { useEffect, useRef, useState } from "preact/hooks";

import { stillTrades } from "./kind";
import { isSeasonOn, weekOf } from "./kickoff";
import { ONE_SEASON } from "./more-facts";
import { meta } from "./more-meta";
import { onScreen } from "./over-leagues";
import { MAIN_TABS, TABS } from "./tabs";
import type { LeagueTab, TabProps } from "./types";

type Where = Pick<TabProps, "storage" | "platform">;

/** The row of the league on screen, for the page's first drawing (site/theme-init.js). */
export const ROW_KEY = "ontheclock.league.row.v1";
const ROWS_KEY = "ontheclock.league.rows.v1";
const KEEP = 20;

const HISTORY = meta("history").id;
/** The words on the buttons: the row is tight on a phone. */
const SHORT: Readonly<Record<string, string>> = {
  [meta("recap").id]: "Recap",
  [meta("standings").id]: "Standings",
  [HISTORY]: "History",
};

/** No league of this season is over before this week, so one that is was last season's. */
const EARLIEST_END = 14;

/** From the opening game on, last season's row gives way whatever was kept. */
const nextSeasonIsOn = (now: number): boolean => isSeasonOn(now) && weekOf(now) < EARLIEST_END;

/** The tabs after the first, from the pages the league has. */
export function afterIds(has: ReadonlySet<string>, trades: boolean): readonly string[] {
  const pages = Object.keys(SHORT).filter((id) => has.has(id) && !(trades && id === HISTORY));
  return trades ? [...pages, "trade"] : pages;
}

function keptRows(storage: TabProps["storage"]): Record<string, unknown> {
  try {
    const kept: unknown = JSON.parse(storage.getItem(ROWS_KEY) ?? "{}");
    return typeof kept === "object" && kept !== null ? (kept as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

function keptRow(where: Where): readonly string[] | null {
  const kept = keptRows(where.storage)[onScreen(where) ?? ""];
  if (typeof kept !== "string") return null;
  return kept.split(" ").filter((id) => id in SHORT || id === "trade");
}

function keepRow(where: Where, row: readonly string[] | null): void {
  const { storage } = where;
  const league = onScreen(where);
  if (league === null) return;
  const text = row?.join(" ") ?? "";
  const rows = keptRows(storage);
  try {
    if ((storage.getItem(ROW_KEY) ?? "") !== text) storage.setItem(ROW_KEY, text);
    if ((rows[league] ?? "") === text) return;
    const rest = Object.entries(rows).filter(([id]) => id !== league);
    const next = text === "" ? rest : [...rest, [league, text] as const].slice(-KEEP);
    storage.setItem(ROWS_KEY, JSON.stringify(Object.fromEntries(next)));
  } catch {
    // Nowhere to keep it: the season's tabs stay, and the closed ones lead on.
  }
}

const SEASON = MAIN_TABS.slice(1).map((tab) => tab.id);

/** The tabs of the row, the first one included. */
const tabsOf = (row: readonly string[]): readonly LeagueTab[] =>
  [MAIN_TABS[0]?.id, ...row].flatMap((id) => {
    const tab = TABS.find((one) => one.id === id);
    const short = SHORT[id ?? ""];
    return tab === undefined ? [] : [short === undefined ? tab : { ...tab, short }];
  });

/** `league`: the league as opened. `over`: its season is, as far as is known now. `pages`: the
 * ids of the pages it has under More. `seasons`: what is known of its history. */
export function useTabRow(
  props: Where & Pick<TabProps, "now">,
  league: string,
  over: boolean,
  pages: readonly string[],
  seasons: string | null | undefined,
): readonly LeagueTab[] {
  const kept = keptRow(props);
  const has = new Set(pages);
  // Only this week's visits know that it has one season: what was kept says it after.
  // A row with Trades has no History either way, so it says nothing of it.
  const without = kept !== null && !kept.includes(HISTORY) && !kept.includes("trade");
  if (seasons === ONE_SEASON || without) has.delete(HISTORY);
  const after = over && !nextSeasonIsOn(props.now()) ? afterIds(has, stillTrades(props)) : null;
  const row = after === null || after.length === 0 ? null : after;
  const shown = useRef<{ league: string; row: readonly string[] } | null>(null);
  if (shown.current?.league !== league) shown.current = { league, row: row ?? SEASON };
  const latest = useRef(row);
  latest.current = row;
  const text = row?.join(" ") ?? null;
  useEffect(() => keepRow(props, row), [league, text]);
  const [, redraw] = useState(0);
  useEffect(() => {
    const woke = (): void => {
      if (document.visibilityState !== "visible" || shown.current === null) return;
      const next = latest.current ?? SEASON;
      if (next.join() === shown.current.row.join()) return;
      shown.current = { ...shown.current, row: next };
      redraw((n) => n + 1);
    };
    document.addEventListener("visibilitychange", woke);
    return () => document.removeEventListener("visibilitychange", woke);
  }, []);
  return tabsOf(shown.current.row);
}
