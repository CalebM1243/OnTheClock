/** When a league's draft is, in the reader's own time zone, for the Off-season page. */
import type { ComingDraft } from "./draft-state";

const DAY = 86_400_000;

export interface DraftWords {
  /** The card's title; null: nothing to count down to, so the weeks to kickoff lead. */
  readonly title: string | null;
  /** Under the title: how far off it is, or that there is no date. */
  readonly line: string;
  /** Its day has come, or it is on: following it is the thing to do. */
  readonly today: boolean;
}

/** Days from one calendar day to another in a time zone: 11 PM to 1 AM is one day. */
function daysBetween(from: number, to: number, timeZone: string | undefined): number {
  const day = (ms: number): number => {
    const parts = new Intl.DateTimeFormat("en-US", {
      year: "numeric",
      month: "numeric",
      day: "numeric",
      timeZone,
    }).formatToParts(ms);
    const part = (type: string): number => Number(parts.find((p) => p.type === type)?.value);
    return Date.UTC(part("year"), part("month") - 1, part("day"));
  };
  return Math.round((day(to) - day(from)) / DAY);
}

/** "Friday, May 12 at 7:00 PM". */
function dayAndTime(at: number, timeZone: string | undefined): readonly [string, string] {
  const when = new Date(at);
  return [
    when.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", timeZone }),
    when.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone }),
  ];
}

/** What to say about a draft that is still to come. `timeZone` is for tests. */
export function draftWords(draft: ComingDraft, now: number, timeZone?: string): DraftWords {
  if (draft.onNow) return { title: "Your draft is on now", line: "", today: true };
  const { start } = draft;
  // A date a day past, on a draft that has not begun, is no longer a date (as on the
  // Draft page, next-drafts.ts): the commissioner never started it then.
  if (start === null || start < now - DAY) {
    return { title: null, line: "Your draft has no date yet.", today: false };
  }
  const [day, time] = dayAndTime(start, timeZone);
  const days = daysBetween(now, start, timeZone);
  if (start < now) {
    const was = days === 0 ? "today" : "yesterday";
    return {
      title: `Your draft was set for ${was} at ${time}`,
      line: "It hasn't started yet.",
      today: true,
    };
  }
  if (days === 0) return { title: `Your draft is today at ${time}`, line: "", today: true };
  return {
    title: `Your draft is ${day} at ${time}`,
    line: days === 1 ? "Tomorrow." : `In ${days} days.`,
    today: false,
  };
}
