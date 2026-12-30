/**
 * How long until a draft, as the Draft page's big figure says it: "13 days", "3 h 20 min",
 * "9:41" in the last hour. Never a negative number: a date that passed with no draft is
 * "Starting now" for a few minutes, then "Not started yet".
 */
import { useEffect, useState } from "preact/hooks";

const SECOND = 1000;
const MINUTE = 60 * SECOND;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
/** From the last hour until the draft is over: practicing is the wrong thing to offer. */
export const isNear = (kind: Countdown["kind"]): boolean =>
  kind === "clock" || kind === "starting" || kind === "late" || kind === "on";

/** A draft rarely starts on the second: this long after its time it is still "now". */
const STARTING = 10 * MINUTE;

/** One number of the figure and the small word after it ("" for a clock's "9:41"). */
export interface Part {
  readonly number: string;
  readonly unit: string;
}

export interface Countdown {
  /** "none": no date is set. "late": the date has passed and the draft hasn't begun. */
  readonly kind: "days" | "hours" | "clock" | "starting" | "late" | "on" | "none";
  /** The figure as numbers, for "days", "hours" and "clock"; else empty. */
  readonly parts: readonly Part[];
  /** The figure in words, for the rest. */
  readonly words: string;
  /** When the figure changes next (ms from now); null: it doesn't. */
  readonly next: number | null;
}

const worded = (kind: Countdown["kind"], words: string, next: number | null = null): Countdown => ({
  kind,
  parts: [],
  words,
  next,
});

/** Midnights between two times in the reader's own time zone: "13 days" is what a calendar
 * says, not blocks of 24 hours. */
function nights(from: number, to: number): number {
  const day = (ms: number): number => {
    const d = new Date(ms);
    return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / DAY;
  };
  return day(to) - day(from);
}

export function countdown(start: number | null, onNow: boolean, now: number): Countdown {
  if (onNow) return worded("on", "On now");
  if (start === null) return worded("none", "No date yet");
  const left = start - now;
  if (left <= -STARTING) return worded("late", "Not started yet");
  if (left <= 0) return worded("starting", "Starting now", left + STARTING);
  // No night between them although a day is left: the day the clocks fall back has 25 hours.
  const days = left >= DAY ? nights(now, start) : 0;
  if (days > 0) {
    const unit = days === 1 ? "day" : "days";
    // Looked at again each minute: that covers midnight, a clock change and a day left.
    return { kind: "days", parts: [{ number: String(days), unit }], words: "", next: MINUTE };
  }
  if (left >= HOUR) {
    const minutes = Math.floor(left / MINUTE);
    const parts = [
      { number: String(Math.floor(minutes / 60)), unit: "h" },
      { number: String(minutes % 60), unit: "min" },
    ];
    return { kind: "hours", parts, words: "", next: (left % MINUTE) + 1 };
  }
  // Rounded up, so the last thing shown before "Starting now" is 0:01.
  const seconds = Math.ceil(left / SECOND);
  const number = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  return { kind: "clock", parts: [{ number, unit: "" }], words: "", next: left % SECOND || SECOND };
}

/** The countdown, kept right: by the second in the last hour, by the minute before it, and
 * at once when the page is looked at again (a phone stops timers while it is locked). */
export function useCountdown(
  start: number | null,
  onNow: boolean,
  clock: () => number = Date.now,
): Countdown {
  const [now, setNow] = useState(clock);
  const shown = countdown(start, onNow, now);
  useEffect(() => {
    const tick = (): void => setNow(clock());
    const seen = (): void => {
      if (document.visibilityState !== "hidden") tick();
    };
    const timer = shown.next === null ? undefined : setTimeout(tick, shown.next);
    document.addEventListener("visibilitychange", seen);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", seen);
    };
  }, [start, onNow, now]);
  return shown;
}
