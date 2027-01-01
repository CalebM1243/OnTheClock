/** The news page's words for days. A day is a plain date ("2027-01-02"), never a time. */
const at = (day: string): Date => new Date(`${day}T12:00:00Z`);

const format = (day: string, options: Intl.DateTimeFormatOptions): string =>
  at(day).toLocaleDateString("en-US", { ...options, timeZone: "UTC" });

const daysBefore = (day: string, today: string): number =>
  Math.round((at(today).getTime() - at(day).getTime()) / 86_400_000);

export function dayTitle(day: string, today: string): string {
  const back = daysBefore(day, today);
  if (back === 0) return "Today";
  if (back === 1) return "Yesterday";
  return `${format(day, { weekday: "long" })}, ${format(day, { month: "long", day: "numeric" })}`;
}

/** "Nothing new since Tuesday.": the day the list starts from. */
export function nothingSince(today: string, days: number): string {
  const first = at(today);
  first.setUTCDate(first.getUTCDate() - days);
  const day = first.toISOString().slice(0, 10);
  return days <= 7
    ? `Nothing new since ${format(day, { weekday: "long" })}.`
    : `Nothing new since ${format(day, { month: "long", day: "numeric" })}.`;
}

const SOURCES: Readonly<Record<string, string>> = {
  players: "the player list",
  injuries: "injuries",
  moves: "club changes",
  depth: "depth charts",
  snaps: "playing time",
  adds: "today's adds",
  headlines: "headlines",
};

export const missingWords = (missing: readonly string[]): string =>
  `Couldn't read ${missing.map((m) => SOURCES[m] ?? m).join(" or ")} just now.`;
