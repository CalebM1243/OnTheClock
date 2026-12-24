/**
 * Says what is new when an open page's answer is replaced by a re-read (issue #1015): a
 * starter ruled out meanwhile, a new empty spot, a new change to make. The answer is swapped
 * quietly by `useLiveRead`; this is the one line that tells the person it happened.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, LineupSwapOut, WaiverAdvice } from "../core/api.gen";
import { clockText } from "./keep-current";

/** What changed: the items named (most urgent first) and where "Show me" goes. */
export interface Found {
  readonly items: readonly string[];
  /** The id of the heading to scroll to. */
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

/** What `after` has that `before` did not: starters newly ruled out or empty spots (named
 * first), then new changes to make. Nothing when the week or team differs, when only points
 * or odds moved, or when something went away. */
export function whatChanged(before: LineupOut, after: LineupOut): Found | null {
  if (before.week !== after.week || before.team !== after.team) return null;
  const hadPlayer = new Set(
    before.holes.flatMap((h) => (h.player === null ? [] : [h.player.playerId])),
  );
  const hadEmpty = before.holes.filter((h) => h.player === null).map((h) => h.slot);
  const holes: string[] = [];
  for (const hole of after.holes) {
    if (hole.player !== null) {
      if (!hadPlayer.has(hole.player.playerId)) holes.push(`${hole.player.name} is ${hole.reason}`);
      continue;
    }
    const at = hadEmpty.indexOf(hole.slot);
    if (at >= 0) hadEmpty.splice(at, 1);
    else holes.push(`${hole.slot} is empty`);
  }
  const hadSwap = new Set(before.changes.map(swapKey));
  const changes = after.changes.filter((c) => !hadSwap.has(swapKey(c))).map(swapText);
  if (holes.length + changes.length === 0) return null;
  return {
    items: [...holes, ...changes],
    target: holes.length > 0 ? "otl-lineup-holes" : "otl-lineup-changes",
  };
}

/** The Waivers tab: a rostered player with a new injury status, or a top pickup that was not in the earlier top three. */
export function whatChangedWaivers(before: WaiverAdvice, after: WaiverAdvice): Found | null {
  if (before.week !== after.week) return null;
  const was = new Map(before.roster.map((p) => [p.playerId, p.injury]));
  const items = after.roster
    .filter((p) => was.has(p.playerId) && p.injury !== null && was.get(p.playerId) !== p.injury)
    .map((p) => `${p.name} is now ${p.injury ?? ""}`);
  // Two near-equal pickups swapping places is not news: only a top pickup not in the
  // earlier top three is.
  const first = after.moves[0]?.add;
  const hadTop = new Set(before.moves.slice(0, 3).map((m) => m.add.playerId));
  if (first !== undefined && !hadTop.has(first.playerId)) {
    items.push(`the top pickup is now ${first.name}`);
  }
  return items.length === 0 ? null : { items, target: "otl-moves-title" };
}

export interface News extends Found {
  /** When the answer it is new against arrived (ms). */
  readonly since: number;
}

/** Compares each answer with the one before it. `value` is the good answer on screen, or
 * `null` (nothing yet, a league change, or a page that isn't an answer): the first answer
 * after that says nothing. A line not dismissed is replaced by a newer one. */
export function useNews<T>(
  value: T | null,
  arrivedAt: number | null,
  diff: (before: T, after: T) => Found | null,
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
      if (found !== null) setNews({ ...found, since: last.at });
    }
    before.current = { value, at: arrivedAt ?? Date.now() };
    // `diff` is a pure function of its arguments; only a new answer is a reason to compare.
  }, [value]);
  return { news, dismiss: () => setNews(null) };
}

/** Scrolls to the heading and puts the focus on it (headings carry `tabIndex={-1}`). */
function showMe(id: string): void {
  const heading = document.getElementById(id);
  if (heading === null) return;
  heading.scrollIntoView({ block: "start" });
  heading.focus({ preventScroll: true });
}

/** The line, stuck to the bottom of the screen above the phone's home bar. The status
 * region is on the page from the start and filled later, so a screen reader reads it once. */
export function WhatChanged(props: {
  readonly news: News | null;
  readonly onDismiss: () => void;
}): JSX.Element {
  const { news } = props;
  return (
    <div class="otl-whatsnew" role="status">
      {news !== null && (
        <div class="otl-whatsnew-bar">
          <p>
            New since {clockText(news.since)}: {listItems(news.items)}.
          </p>
          <div class="otl-whatsnew-actions">
            <button type="button" class="ot-btn" onClick={() => showMe(news.target)}>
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
