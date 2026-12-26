/** Sleeper's nightly pause of a slow draft: the pick clock stands still from
 * `startMinute` to `endMinute`, in minutes after midnight UTC (it may cross midnight). */

export interface NightPause {
  readonly startMinute: number;
  readonly endMinute: number;
}

const DAY = 86_400_000;
const MINUTE = 60_000;

/** The pause that starts on the UTC day `day` (days since 1970), in ms. */
function pauseOn(day: number, pause: NightPause): readonly [number, number] {
  const start = day * DAY + pause.startMinute * MINUTE;
  const end = day * DAY + pause.endMinute * MINUTE;
  return [start, end > start ? end : end + DAY];
}

/** How long the clock stood still between two times (ms). */
export function pausedMs(fromMs: number, toMs: number, pause: NightPause): number {
  let still = 0;
  // From the day before: a pause that crosses midnight starts there.
  for (let day = Math.floor(fromMs / DAY) - 1; day <= Math.floor(toMs / DAY); day += 1) {
    const [start, end] = pauseOn(day, pause);
    still += Math.max(0, Math.min(end, toMs) - Math.max(start, fromMs));
  }
  return still;
}

/** When the pause that `nowMs` is in ends; null outside it. */
export function pausedUntil(nowMs: number, pause: NightPause): number | null {
  const today = Math.floor(nowMs / DAY);
  for (const day of [today - 1, today]) {
    const [start, end] = pauseOn(day, pause);
    if (nowMs >= start && nowMs < end) return end;
  }
  return null;
}
