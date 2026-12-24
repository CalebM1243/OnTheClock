/**
 * Says what is new when an open page's answer is replaced by a re-read (issue #1015): a
 * starter ruled out meanwhile, a new empty spot, a new change to make. The answer is swapped
 * quietly by `useLiveRead`; this is the one line that tells the person it happened.
 */
import { Fragment, type JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, LineupSwapOut, WaiverAdvice } from "../core/api.gen";
import { clockText } from "./keep-current";

/** One thing that is new: a stable key (to see later whether it still holds), what to say,
 * and the heading "Show me" goes to. */
export interface Item {
  readonly key: string;
  readonly text: string;
  readonly target: string;
}

const MOST_NAMED = 2;

/** "A, B and 1 more": the first two items, then how many were left out. */
export function listItems(items: readonly string[]): string {
  const shown = items.slice(0, MOST_NAMED).join(", ");
  const rest = items.length - MOST_NAMED;
  return rest > 0 ? `${shown} and ${rest} more` : shown;
}

function swapKey(swap: LineupSwapOut): string {
  return `${swap.start?.playerId ?? ""}>${swap.sit?.playerId ?? ""}`;
}

function swapText(swap: LineupSwapOut): string {
  const start = swap.start === null ? [] : [`start ${swap.start.name}`];
  const sit = swap.sit === null ? [] : [`sit ${swap.sit.name}`];
  return [...start, ...sit].join(", ");
}

const HOLES = "otl-lineup-holes";
const CHANGES = "otl-lineup-changes";

/** What `after` has that `before` did not: starters newly ruled out or empty spots (named
 * first), then new changes to make. Nothing when the week or team differs, when only points
 * or odds moved, or when something went away. */
export function whatChanged(before: LineupOut, after: LineupOut): Item[] {
  if (before.week !== after.week || before.team !== after.team) return [];
  const hadPlayer = new Set(
    before.holes.flatMap((h) => (h.player === null ? [] : [h.player.playerId])),
  );
  const hadEmpty = before.holes.filter((h) => h.player === null).map((h) => h.slot);
  const items: Item[] = [];
  for (const hole of after.holes) {
    if (hole.player !== null) {
      if (!hadPlayer.has(hole.player.playerId)) {
        const text = `${hole.player.name} is ${hole.reason}`;
        items.push({ key: `hole:${hole.player.playerId}`, text, target: HOLES });
      }
      continue;
    }
    const at = hadEmpty.indexOf(hole.slot);
    if (at >= 0) hadEmpty.splice(at, 1);
    else items.push({ key: `empty:${hole.slot}`, text: `${hole.slot} is empty`, target: HOLES });
  }
  const hadSwap = new Set(before.changes.map(swapKey));
  for (const change of after.changes.filter((c) => !hadSwap.has(swapKey(c)))) {
    items.push({ key: `swap:${swapKey(change)}`, text: swapText(change), target: CHANGES });
  }
  return items;
}

/** Whether an item from `whatChanged` still holds in the newer answer: the hole is still
 * there and his game hasn't started, the change is still advised and both players are free. */
export function lineupItemHolds(item: Item, now: LineupOut): boolean {
  const [kind, id = ""] = item.key.split(/:(.*)/s);
  if (kind === "hole") {
    return now.holes.some((h) => h.player?.playerId === id && !h.player.locked);
  }
  if (kind === "empty") return now.holes.some((h) => h.player === null && h.slot === id);
  const swap = now.changes.find((c) => swapKey(c) === id);
  return swap !== undefined && swap.start?.locked !== true && swap.sit?.locked !== true;
}

/** The Waivers tab: a rostered player with a new injury status, or a top pickup that was not in the earlier top three. */
export function whatChangedWaivers(before: WaiverAdvice, after: WaiverAdvice): Item[] {
  if (before.week !== after.week) return [];
  const was = new Map(before.roster.map((p) => [p.playerId, p.injury]));
  const items: Item[] = after.roster
    .filter((p) => was.has(p.playerId) && p.injury !== null && was.get(p.playerId) !== p.injury)
    .map((p) => ({
      key: `injury:${p.playerId}:${p.injury ?? ""}`,
      text: `${p.name} is now ${p.injury ?? ""}`,
      target: "otl-moves-title",
    }));
  // Two near-equal pickups swapping places is not news: only a top pickup not in the
  // earlier top three is.
  const first = after.moves[0]?.add;
  const hadTop = new Set(before.moves.slice(0, 3).map((m) => m.add.playerId));
  if (first !== undefined && !hadTop.has(first.playerId)) {
    const text = `the top pickup is now ${first.name}`;
    items.push({ key: `top:${first.playerId}`, text, target: "otl-moves-title" });
  }
  return items;
}

/** Whether a Waivers item still holds: the player has that status still, or is still first. */
export function waiverItemHolds(item: Item, now: WaiverAdvice): boolean {
  const [kind, ...rest] = item.key.split(":");
  if (kind === "top") return now.moves[0]?.add.playerId === rest[0];
  return now.roster.some((p) => p.playerId === rest[0] && p.injury === rest.slice(1).join(":"));
}

export interface News {
  readonly items: readonly Item[];
  /** When the answer it is new against arrived (ms). */
  readonly since: number;
}

/** Compares each answer with the one before it. `value` is the good answer on screen, or
 * `null` (nothing yet, a league change, or a page that isn't an answer): the first answer
 * after that says nothing. New items replace the line; otherwise the items that no longer
 * hold are dropped, and with none left the line goes. */
export function useNews<T>(
  value: T | null,
  arrivedAt: number | null,
  diff: (before: T, after: T) => Item[],
  holds: (item: Item, now: T) => boolean,
): { readonly news: News | null; readonly dismiss: () => void } {
  const before = useRef<{ readonly value: T; readonly at: number } | null>(null);
  const [news, setNews] = useState<News | null>(null);
  useEffect(() => {
    if (value === null) {
      before.current = null;
      setNews(null);
      return;
    }
    const last = before.current;
    if (last !== null && last.value !== value) {
      const found = diff(last.value, value);
      setNews((old) => {
        if (found.length > 0) return { items: found, since: last.at };
        const kept = old?.items.filter((item) => holds(item, value)) ?? [];
        return old === null || kept.length === 0 ? null : { items: kept, since: old.since };
      });
    }
    before.current = { value, at: arrivedAt ?? Date.now() };
    // `diff` and `holds` are pure; only a new answer is a reason to compare.
  }, [value]);
  return { news, dismiss: () => setNews(null) };
}

/** "9:50 AM", or "Sat 7:34 PM" when the earlier answer is from another day. */
export function sinceText(at: number, now: number): string {
  const day = (t: number): string => new Date(t).toDateString();
  if (day(at) === day(now)) return clockText(at);
  const weekday = new Date(at).toLocaleDateString("en-US", { weekday: "short" });
  return `${weekday} ${clockText(at)}`;
}

const FALLBACKS = [HOLES, CHANGES, "otl-lineup-best", "otl-moves-title"];

/** Scrolls to the first heading that is on the page, the items' own first, and puts the
 * focus on it (headings carry `tabIndex={-1}`). */
function showMe(items: readonly Item[]): void {
  for (const id of [...items.map((item) => item.target), ...FALLBACKS]) {
    const heading = document.getElementById(id);
    if (heading === null) continue;
    heading.scrollIntoView({ block: "start" });
    heading.focus({ preventScroll: true });
    return;
  }
}

/** The line, stuck to the bottom of the screen above the phone's home bar. The status
 * region is on the page from the start and filled later, so a screen reader reads it once;
 * it speaks only for what is added, so an item dropping out is not read again (each item
 * and its separator is its own keyed element). */
export function WhatChanged(props: {
  readonly news: News | null;
  readonly now: number;
  readonly onDismiss: () => void;
}): JSX.Element {
  const { news } = props;
  const named = news === null ? [] : news.items.slice(0, MOST_NAMED);
  const rest = news === null ? 0 : news.items.length - MOST_NAMED;
  return (
    <div class="otl-whatsnew" role="status" aria-live="polite" aria-relevant="additions">
      {news !== null && (
        <div class="otl-whatsnew-bar">
          <p>
            <span key="since">New since {sinceText(news.since, props.now)}: </span>
            {named.map((item, i) => (
              <Fragment key={item.key}>
                {i > 0 && <span key={`sep:${item.key}`}>, </span>}
                <span>{item.text}</span>
              </Fragment>
            ))}
            {rest > 0 && <span key="more"> and {rest} more</span>}
            <span key="end">.</span>
          </p>
          <div class="otl-whatsnew-actions">
            <button type="button" class="ot-btn" onClick={() => showMe(news.items)}>
              Show me
            </button>
            <button type="button" class="ot-btn" onClick={props.onDismiss}>
              Dismiss
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
