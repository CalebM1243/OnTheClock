/**
 * "Sunday Crew drafts in 19 min" (issue #1484): the league pages remember the last league,
 * so another league's draft tonight would go unsaid. One row, for the soonest draft that is
 * on or starts within three hours, among leagues other than the one on the page.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { draftsSeenDone } from "../dashboard/draft-record-store";
import type { TextStore } from "../dashboard/remembered";
import {
  countIsOld,
  hasSeveral,
  isAllLeagues,
  LEAGUES_ID,
  myUsername,
  rememberCount,
} from "./league-count";
import { espnLeagueNow, type LeagueChoice, type LeagueFetch, type Platform } from "./load";
import { DRAFTS_KEY, type DraftNote, type KeptDraft } from "./draft-note";
import { loadAllLeagues } from "./more-loader";

export const SOON_MS = 3 * 60 * 60_000;
/** A date this far past, on a draft never seen to begin, is no longer a date (as in
 * next-drafts.ts). */
const LATE_MS = 24 * 60 * 60_000;
/** A kept list this new is not asked for again. */
export const FRESH_MS = 5 * 60_000;
/** The page's own numbers go first (#1073). */
export const IDLE_MS = 4000;

export interface Here {
  readonly platform: Platform;
  readonly leagueId: string | null;
}

const isDraft = (one: unknown): one is KeptDraft => {
  const d = (one ?? {}) as Record<string, unknown>;
  return (
    (d["platform"] === "sleeper" || d["platform"] === "espn") &&
    typeof d["leagueId"] === "string" &&
    typeof d["name"] === "string" &&
    (d["draftId"] === null ||
      (typeof d["draftId"] === "string" && /^\d{1,25}$/.test(d["draftId"]))) &&
    (d["start"] === null || Number.isFinite(d["start"])) &&
    typeof d["onNow"] === "boolean"
  );
};

export function readDrafts(store: TextStore): DraftNote | null {
  try {
    const kept = JSON.parse(store.getItem(DRAFTS_KEY) ?? "null") as Partial<
      Record<keyof DraftNote, unknown>
    > | null;
    if (typeof kept?.at !== "number" || !Array.isArray(kept.drafts)) return null;
    return { at: kept.at, drafts: kept.drafts.filter(isDraft) };
  } catch {
    return null;
  }
}

/** The kept drafts that may still be on or to come. A list from before a draft says nothing of
 * how it went: a draft this device followed to its end is over, and one that began hours ago
 * is left out until the list is read again, a few seconds after the page. */
export function notOver(store: TextStore, now: number): readonly KeptDraft[] {
  const note = readDrafts(store);
  if (note === null) return [];
  const done = draftsSeenDone(store);
  return note.drafts.filter((d) => {
    if (d.draftId !== null && done.includes(d.draftId)) return false;
    if (d.onNow) return now - note.at <= SOON_MS;
    return d.start === null || note.at >= d.start || now - d.start < SOON_MS;
  });
}

/** The drafts to speak of, the one on now or soonest first. */
export function draftsSoon(
  drafts: readonly KeptDraft[],
  here: Here | null,
  now: number,
): readonly KeptDraft[] {
  const rank = (d: KeptDraft): number => (d.onNow ? -Infinity : (d.start ?? Infinity));
  return drafts
    .filter((d) => d.platform !== here?.platform || d.leagueId !== here.leagueId)
    .filter(
      (d) => d.onNow || (d.start !== null && d.start - now <= SOON_MS && now - d.start < LATE_MS),
    )
    .sort((a, b) => (rank(a) < rank(b) ? -1 : rank(a) > rank(b) ? 1 : 0));
}

/** "drafts in 2 h 5 min", by the second in the last minute. */
export function draftLine(draft: KeptDraft, now: number, timeZone?: string): string {
  if (draft.onNow) return "is drafting now";
  const start = draft.start ?? now;
  const left = start - now;
  if (left <= 0) {
    // Its time has come, but no list has said that it began.
    const zone = timeZone === undefined ? {} : { timeZone };
    const at = new Date(start).toLocaleTimeString("en-US", {
      hour: "numeric",
      minute: "2-digit",
      ...zone,
    });
    return `was set to draft at ${at}`;
  }
  if (left <= 60_000) return `drafts in ${Math.ceil(left / 1000)} s`;
  const minutes = Math.ceil(left / 60_000);
  if (minutes < 60) return `drafts in ${minutes} min`;
  const rest = minutes % 60;
  return `drafts in ${Math.floor(minutes / 60)} h${rest === 0 ? "" : ` ${rest} min`}`;
}

/** How long until the words can change: to the next whole minute left, or second. */
function untilNext(drafts: readonly KeptDraft[], now: number): number | null {
  const waits = drafts.flatMap((d) => {
    if (d.onNow || d.start === null) return [];
    const left = d.start - now;
    if (left > SOON_MS) return [left - SOON_MS];
    if (left <= 0) return [];
    const step = left <= 60_000 ? 1000 : 60_000;
    return [((left - 1) % step) + 1];
  });
  return waits.length === 0 ? null : Math.min(...waits, 60 * 60_000);
}

/** Whether the kept list is worth asking for again: there is none, or a draft in it is near
 * and may have moved, begun or ended. A list with no draft to come is left alone (the weekly
 * count of leagues renews it). */
function worthAsking(store: TextStore, now: number): boolean {
  const note = readDrafts(store);
  if (note === null) return true;
  const age = now - note.at;
  return note.drafts.some((d) => {
    if (d.onNow) return age >= FRESH_MS;
    if (d.start === null || Math.abs(d.start - now) >= LATE_MS) return false;
    // Its time came since the list was read: asked once more, to hear that it is on.
    return age >= FRESH_MS || (d.start <= now && note.at < d.start);
  });
}

export interface Props {
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly now: () => number;
  /** The site and league the tabs show: that league's own card speaks for it. */
  readonly platform: Platform;
  readonly choice: LeagueChoice | null;
  /** The page's view. A row that comes late waits for the next one if the page is scrolled. */
  readonly view: string;
  /** Opens "Your leagues", which lists every draft. */
  readonly onAll: () => void;
}

/** The league on the page, `null` on all your leagues. ESPN's is the one picked, else the
 * first of the whole list, which may have drafted long ago. Until that list is read, the
 * first with a draft to come may be the one here, so nothing is said of it. */
function pageLeague(
  { storage, view, platform, choice }: Props,
  drafts: readonly KeptDraft[],
): Here | null {
  if (isAllLeagues(view)) return null;
  if (platform !== "espn") return { platform, leagueId: choice?.leagueId ?? null };
  const first = drafts.find((d) => d.platform === "espn")?.leagueId ?? null;
  return { platform, leagueId: espnLeagueNow(storage) ?? first };
}

/** Draws again when the words are due to change. */
function useClock(drafts: readonly KeptDraft[], now: number): void {
  const [, redraw] = useState(0);
  const wait = untilNext(drafts, now);
  useEffect(() => {
    if (wait === null) return undefined;
    const timer = setTimeout(() => redraw((n) => n + 1), wait);
    return () => clearTimeout(timer);
  });
}

/** Reads the list once the page has settled, if the kept one is missing or may be out of
 * date. While the count of leagues is due, that read is the one, and no second goes out. */
function useFreshList(props: Props): void {
  const { storage, fetch, serverUrl, token, now } = props;
  const [, redraw] = useState(0);
  const at = now();
  const due = hasSeveral(storage) && !countIsOld(storage, at) && worthAsking(storage, at);
  useEffect(() => {
    if (!due) return undefined;
    let live = true;
    const timer = setTimeout(() => {
      // The page's own list may have come meanwhile ("Your leagues" reads it at once).
      if (!worthAsking(storage, now())) {
        redraw((n) => n + 1);
        return;
      }
      const who = myUsername(storage);
      void loadAllLeagues()
        .then(async (code) => {
          const yahoo = code.yahooAsk(storage);
          const mine = await code.loadMyLeagues({ fetch, serverUrl, token }, who, yahoo);
          if (!live) return;
          rememberCount(storage, mine, now());
          code.keepDrafts(storage, mine, now());
          redraw((n) => n + 1);
        })
        .catch(() => undefined); // Its code didn't arrive: asked on a later visit.
    }, IDLE_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [due, storage, fetch, serverUrl, token]);
}

/** Whether the row may be drawn: at once when it is known as the view opens. One that turns
 * up later would push a scrolled page down under the reader, so it waits there. */
function useNoJump(wanted: boolean, view: string): boolean {
  const shown = useRef({ view, on: false });
  if (shown.current.view !== view) shown.current = { view, on: false };
  if (!wanted) shown.current.on = false;
  else if (!shown.current.on) {
    shown.current.on = typeof window === "undefined" || window.scrollY < 8;
  }
  return shown.current.on;
}

export function OtherDraft(props: Props): JSX.Element | null {
  const { storage, view } = props;
  const now = props.now();
  useFreshList(props);
  const all = hasSeveral(storage) ? notOver(storage, now) : [];
  const soon = draftsSoon(all, pageLeague(props, all), now);
  useClock(all, now);
  const show = useNoJump(soon.length > 0, view);
  const first = soon[0];
  if (!show || first === undefined) return null;
  const more = soon.length - 1;
  return (
    <div class="otl-otherdraft" role="region" aria-label="Another league's draft">
      <style>{OTHER_DRAFT_CSS}</style>
      <p>
        <strong>{first.name}</strong> <span>{draftLine(first, now)}</span>
        {more > 0 && (
          <>
            {" "}
            {view === LEAGUES_ID ? (
              <span>and {more} more</span>
            ) : (
              <button type="button" onClick={props.onAll}>
                and {more} more
              </button>
            )}
          </>
        )}
      </p>
      {first.draftId !== null && (
        <a class="ot-btn" data-kind="primary" href={`../?draft=${first.draftId}`}>
          Open the draft
        </a>
      )}
    </div>
  );
}

export const OTHER_DRAFT_CSS = `
.otl-otherdraft { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2) var(--ot-space-3); padding: var(--ot-space-2) var(--ot-space-3); border: 1px solid var(--ot-accent); border-radius: var(--ot-radius-md); background: color-mix(in srgb, var(--ot-accent) 14%, var(--ot-surface)); }
.otl-otherdraft p { flex: 1 1 12em; min-width: 0; margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.otl-otherdraft p span { white-space: nowrap; }
.otl-otherdraft p button { display: inline-block; padding: 12px 0; margin: -12px 0; border: 0; background: none; font: inherit; color: var(--ot-accent-text); text-decoration: underline; cursor: pointer; }
.otl-otherdraft .ot-btn { flex: none; min-height: 44px; }
`;
