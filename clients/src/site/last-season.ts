/** The one line shown wherever an ESPN league is used as its last season ended, because its
 * newer read has run out (issue #3044). The server says it of a practice draft itself. */

/** `readAt`: epoch milliseconds, or an ISO time. The day is the server's (UTC). */
export function lastSeasonLine(readAt: number | string): string {
  const day = new Date(readAt).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  });
  return `Your league as it was on ${day}. Open it on ESPN after it is renewed to bring it up to date.`;
}
