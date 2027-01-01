/** Times in words, made by hand and not by the browser, which is slow at it. */
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "Sun", on the reader's calendar. */
export const weekday = (when: Date): string => WEEKDAYS[when.getDay()] ?? "";

/** "12:00 PM" on the reader's clock. By hand: a Lineup asks for some thirty kickoffs, and
 * the browser's own words for them took a phone 20 ms of each change of tab. */
export function clock(when: Date): string {
  const hour = when.getHours();
  const minute = String(when.getMinutes()).padStart(2, "0");
  return `${hour % 12 || 12}:${minute} ${hour < 12 ? "AM" : "PM"}`;
}

export function clockText(at: number): string {
  return clock(new Date(at));
}

/** "9:50 AM", or "Sat 7:34 PM" when that was another day. */
export function sinceText(at: number, now: number): string {
  const day = (t: number): string => new Date(t).toDateString();
  if (day(at) === day(now)) return clockText(at);
  return `${weekday(new Date(at))} ${clockText(at)}`;
}
