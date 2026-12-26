/**
 * Which of a Sleeper user's leagues draft next, and how to say when. The Draft page
 * offers these, soonest first, so draft night never opens on the wrong league.
 */
import type { SleeperUserLeague } from "../core/api.gen";

export const MAX_NEXT_DRAFTS = 3;

/** A date this far past, on a draft that has not begun, is no longer a date: the
 * commissioner never started it then. */
const LATE_MS = 24 * 60 * 60 * 1000;

export interface NextDraft {
  readonly leagueId: string;
  readonly draftId: string;
  readonly name: string;
  readonly onNow: boolean;
  /** When it is set to start (epoch ms); null: no date. */
  readonly start: number | null;
  /** The date as Sleeper has it, however long ago it was: "Was due …". Left out when the
   * server says nothing of dates. */
  readonly due?: number | null;
  readonly teams?: number;
}

function dateOf(league: SleeperUserLeague): number | null {
  const start = (league as { draftStart?: unknown }).draftStart;
  return typeof start === "number" && Number.isFinite(start) ? start : null;
}

/** The leagues that haven't finished drafting: one on now first, then by start time, then
 * those without a date; at most {@link MAX_NEXT_DRAFTS}. */
export function nextDrafts(
  leagues: readonly SleeperUserLeague[],
  now: number,
): readonly NextDraft[] {
  const open: NextDraft[] = [];
  for (const league of leagues) {
    const { status, draftId } = league;
    if (status !== "pre_draft" && status !== "drafting") continue;
    if (typeof draftId !== "string" || !/^\d{1,25}$/.test(draftId)) continue;
    const onNow = status === "drafting";
    const due = onNow ? null : dateOf(league);
    const said = "draftStart" in league;
    open.push({
      leagueId: league.leagueId,
      draftId,
      name: league.name,
      onNow,
      start: due !== null && due > now - LATE_MS ? due : null,
      ...(said ? { due } : {}),
      ...(league.teams === null ? {} : { teams: league.teams }),
    });
  }
  const rank = (d: NextDraft): number => (d.onNow ? -1 : (d.start ?? Number.MAX_SAFE_INTEGER));
  return open.sort((a, b) => rank(a) - rank(b)).slice(0, MAX_NEXT_DRAFTS);
}

/** "On now", "Today, 6:00 PM", "Sun, Sep 5, 6:00 PM", "No date yet", or "" when no date
 * was said either way. */
export function draftWhen(draft: NextDraft, now: number, timeZone?: string): string {
  if (draft.onNow) return "On now";
  if (draft.start === null) return draft.due === undefined ? "" : "No date yet";
  const zone = timeZone === undefined ? {} : { timeZone };
  const day = (ms: number): string => new Date(ms).toLocaleDateString("en-US", zone);
  const time = new Date(draft.start).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
    ...zone,
  });
  if (day(draft.start) === day(now)) return `Today, ${time}`;
  const date = new Date(draft.start).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    ...zone,
  });
  return `${date}, ${time}`;
}
