/**
 * Says what is new when an open page's answer is replaced by a re-read (issue #1015): a
 * starter ruled out meanwhile, a new empty spot, a new change to make. The answer is swapped
 * quietly by `useLiveRead`; this is the one line that tells the person it happened.
 */
import { Fragment, type JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, LineupSwapOut, WaiverAdvice } from "../core/api.gen";
import { sinceText } from "../core/clock";
import { withNames, type Named } from "../player/Tap";
import { focusHeading } from "../site/AgainButton";

/** One thing that is new: a stable key (to see later whether it still holds), what to say,
 * and the heading "Show me" goes to. */
export interface Item {
  readonly key: string;
  readonly text: string;
  readonly target: string;
  /** The players the words name, so each opens his view. */
  readonly who?: readonly (Named | null)[];
}

const MOST_NAMED = 2;

/** One swap, by who starts and who sits. */
export function swapKey(swap: LineupSwapOut): string {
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
  const seenEmpty = new Map<string, number>();
  const items: Item[] = [];
  for (const hole of after.holes) {
    if (hole.player !== null) {
      if (!hadPlayer.has(hole.player.playerId)) {
        const text = `${hole.player.name} is ${hole.reason}`;
        const who = [hole.player];
        items.push({ key: `hole:${hole.player.playerId}`, text, target: HOLES, who });
      }
      continue;
    }
    // Two empty spots of one name are told apart by their order: "RB#0", "RB#1".
    const nth = seenEmpty.get(hole.slot) ?? 0;
    seenEmpty.set(hole.slot, nth + 1);
    const at = hadEmpty.indexOf(hole.slot);
    if (at >= 0) hadEmpty.splice(at, 1);
    else {
      const key = `empty:${hole.slot}#${nth}`;
      items.push({ key, text: `${hole.slot} is empty`, target: HOLES });
    }
  }
  const hadSwap = new Set(before.changes.map(swapKey));
  for (const change of after.changes.filter((c) => !hadSwap.has(swapKey(c)))) {
    const who = [change.start, change.sit];
    items.push({ key: `swap:${swapKey(change)}`, text: swapText(change), target: CHANGES, who });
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
  if (kind === "empty") {
    const [slot = "", nth = "0"] = id.split("#");
    return now.holes.filter((h) => h.player === null && h.slot === slot).length > Number(nth);
  }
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
      who: [p],
    }));
  // Two near-equal pickups swapping places is not news: only a top pickup not in the
  // earlier top three is.
  const first = after.moves[0]?.add;
  const hadTop = new Set(before.moves.slice(0, 3).map((m) => m.add.playerId));
  if (first !== undefined && !hadTop.has(first.playerId)) {
    const text = `the top pickup is now ${first.name}`;
    items.push({ key: `top:${first.playerId}`, text, target: "otl-moves-title", who: [first] });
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

/** Injuries and empty spots are named before changes to make. */
function rank(item: Item): number {
  return /^(hole|empty|injury):/.test(item.key) ? 0 : 1;
}

/** Compares each answer with the one before it. `value` is the good answer on screen, or
 * `null` (nothing yet, a league change, or a page that isn't an answer): the first answer
 * after that says nothing. New items go before the older ones that still hold; items that
 * no longer hold are dropped, and with none left the line goes. */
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
        // Items from the line on screen that still hold stay, with the new ones before them.
        const kept = old?.items.filter((item) => holds(item, value)) ?? [];
        const have = new Set(found.map((item) => item.key));
        const items = [...found, ...kept.filter((item) => !have.has(item.key))].sort(
          (a, b) => rank(a) - rank(b),
        );
        if (items.length === 0) return null;
        return { items, since: kept.length > 0 && old !== null ? old.since : last.at };
      });
    }
    before.current = { value, at: arrivedAt ?? Date.now() };
    // `diff` and `holds` are pure; only a new answer is a reason to compare.
  }, [value]);
  return { news, dismiss: () => setNews(null) };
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
  const dismiss = (): void => {
    focusHeading(); // the button goes with the line
    props.onDismiss();
  };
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
                <span>{withNames(item.text, item.who ?? [])}</span>
              </Fragment>
            ))}
            {rest > 0 && <span key="more"> and {rest} more</span>}
            <span key="end">.</span>
          </p>
          <div class="otl-whatsnew-actions">
            <button type="button" class="ot-btn" onClick={() => showMe(news.items)}>
              Show me
            </button>
            <button type="button" class="ot-btn" onClick={dismiss}>
              Dismiss
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
