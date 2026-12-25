/** Numbers older than this are said where they are read, not only in the fold. */
const OLD_HOURS = 24;

export function isOld(when: string | null, now: number, hours = OLD_HOURS): boolean {
  const at = when === null ? Number.NaN : Date.parse(when);
  return now - at > hours * 3_600_000;
}
