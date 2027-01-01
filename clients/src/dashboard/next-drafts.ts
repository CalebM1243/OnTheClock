/**
 * Which of a Sleeper user's leagues draft next, and how to say when. The Draft page
 * offers these, soonest first, so draft night never opens on the wrong league.
 */
import type { SleeperUserLeague } from "../core/api.gen";
import type { ListedEspnLeague } from "../league/load";

export const MAX_NEXT_DRAFTS = 3;

/** A date this far past, on a draft that has not begun, is no longer a date: the
 * commissioner never started it then. */
const LATE_MS = 24 * 60 * 60 * 1000;

export interface NextDraft {
  /** ESPN's drafts have no number to follow: `draftId` is "". Left out: Sleeper. */
  readonly platform?: "espn";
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
  return soonest(open);
}

const rank = (d: NextDraft): number => (d.onNow ? -1 : (d.start ?? Number.MAX_SAFE_INTEGER));

/** One on now first, then by start time, then those without a date. */
export const soonest = (drafts: readonly NextDraft[]): readonly NextDraft[] =>
  [...drafts].sort((a, b) => rank(a) - rank(b)).slice(0, MAX_NEXT_DRAFTS);

/** The ESPN leagues that haven't drafted, as drafts to come (#2377). */
export function espnDrafts(
  leagues: readonly ListedEspnLeague[],
  now: number,
): readonly NextDraft[] {
  return leagues
    .filter((league) => league.drafted === false && !league.seasonOver)
    .map((league) => {
      const due = league.draftAt ?? null;
      return {
        platform: "espn",
        leagueId: league.leagueId,
        draftId: "",
        name: league.name ?? "Your ESPN league",
        onNow: false,
        start: due !== null && due > now - LATE_MS ? due : null,
        due,
        ...(league.teams === null ? {} : { teams: league.teams }),
      };
    });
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

/** Two drafts closer together than this run into each other. */
export const OVERLAP_MS = 3 * 60 * 60 * 1000;

const atTime = (ms: number, timeZone?: string): string =>
  new Date(ms).toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
    ...(timeZone === undefined ? {} : { timeZone }),
  });

/** For each draft that runs into another, by league: the line both cards say. */
export function overlapLines(
  drafts: readonly Pick<NextDraft, "leagueId" | "start">[],
  timeZone?: string,
): ReadonlyMap<string, string> {
  const dated = drafts
    .flatMap((d) => (d.start === null ? [] : [{ id: d.leagueId, start: d.start }]))
    .sort((a, b) => a.start - b.start);
  const lines = new Map<string, string>();
  dated.forEach((later, i) => {
    const earlier = dated[i - 1];
    if (earlier === undefined || later.start - earlier.start >= OVERLAP_MS) return;
    const line = `Your two drafts overlap: ${atTime(earlier.start, timeZone)} and ${atTime(later.start, timeZone)}`;
    if (!lines.has(earlier.id)) lines.set(earlier.id, line);
    lines.set(later.id, line);
  });
  return lines;
}
