/**
 * The season's dates (issue #2983) as words, calendar events and the More row's line. The
 * server says which dates there are (season_dates.py); times are the reader's own. Pure.
 */
import type { DateRow } from "../core/api.gen";
import { draftUid, type CalendarEntry } from "../site/calendar-file";
import { daysTo, isPast, stands } from "./season-soon";

/** How far ahead a date is called by how many days are left. */
const CLOSE_DAYS = 14;

const day = (ms: number): string =>
  new Date(ms).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });

const moment = (ms: number): string =>
  new Date(ms).toLocaleString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });

function weeks(first: number | null, last: number): string {
  return first === null || first === last
    ? `Week ${String(last)}`
    : `Weeks ${String(first)} to ${String(last)}`;
}

/** "Week 11, ends Mon, Nov 23", "Tue, Nov 17, 11:00 AM", or what the site says in words. */
export function whenWords(row: DateRow): string {
  if (row.at !== null) return moment(Date.parse(row.at));
  if (row.lastWeek === null) return row.note ?? "";
  const ends = row.weekEnds === null ? "" : `, ends ${day(Date.parse(row.weekEnds))}`;
  return weeks(row.firstWeek, row.lastWeek) + ends;
}

/** "today", "tomorrow", "in 6 days"; nothing for what is past or far off. */
export function farWords(row: DateRow, now: number): string {
  const ms = stands(row);
  if (ms === null || isPast(row, now)) return "";
  const days = daysTo(ms, now);
  if (days > CLOSE_DAYS) return "";
  if (days <= 0) return "today";
  return days === 1 ? "tomorrow" : `in ${String(days)} days`;
}

export interface About {
  /** The league's name. */
  readonly name: string;
  /** `sleeper-123`: which league and site, so adding again replaces the events. */
  readonly league: string;
  readonly season: number;
  /** The League rules page's address. */
  readonly link: string;
}

/** A week's date is its last game: what runs to then "ends" that day. */
function summary(row: DateRow, about: About): string {
  if (row.key === "draft") return `${about.name} draft`;
  const ends = row.at === null && row.key !== "deadline" && !row.label.endsWith("ends");
  return `${about.name}: ${row.label}${ends ? " ends" : ""}`;
}

function entry(row: DateRow, about: About, startMs: number): CalendarEntry {
  const draft = row.key === "draft";
  return {
    uid: draft
      ? draftUid(about.league, startMs)
      : `date-${row.key}-${about.league}-${String(about.season)}@handcuff`,
    summary: summary(row, about),
    description: `${whenWords(row)}. Your league's dates: ${about.link}`,
    startMs,
    allDay: row.at === null,
    lengthMs: draft ? 3 * 3600 * 1000 : 3600 * 1000,
    remind: draft ? "-PT1H" : row.key === "deadline" ? "-P1D" : undefined,
  };
}

/** An event for each date still to come. */
export function entries(rows: readonly DateRow[], about: About, now: number): CalendarEntry[] {
  return rows.flatMap((row) => {
    const ms = stands(row);
    return ms === null || isPast(row, now) ? [] : [entry(row, about, ms)];
  });
}
