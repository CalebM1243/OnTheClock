/**
 * Everything the app can do: the League tabs as site search names them (site/jump-list.ts)
 * and the pages beside them as each describes itself (page.json). No third list.
 */
import type { IconName } from "../site/Icon";
import { find, LEAGUE_PLACES, PLACES } from "../site/jump-list";
import { addressOf } from "../site/page-address";
import { EVERYTHING } from "../site/page-everything-rows";

export const GROUPS = [
  "This week",
  "Your league",
  "NFL",
  "Players",
  "Getting ready to draft",
  "For fun",
  "After the season",
] as const;

export interface Entry {
  readonly href: string;
  readonly label: string;
  readonly group: string;
  /** The question it answers. */
  readonly line: string;
  readonly icon: IconName;
  /** A League tab: it needs a connected league. */
  readonly league: boolean;
  /** When it was added (YYYY-MM-DD), for pages that say. */
  readonly added: string;
  /** Opens without an account (`open` in its page.json). */
  readonly open: boolean;
  /** Now a view of another page: found by search, pins and "Opened lately", not listed. */
  readonly inside: boolean;
}

export const ENTRIES: readonly Entry[] = [
  ...LEAGUE_PLACES.map((p) => ({
    href: p.href ?? "",
    label: p.label,
    group: p.group ?? "",
    line: p.line ?? "",
    icon: p.icon,
    league: true,
    added: "",
    open: false,
    inside: false,
  })),
  ...EVERYTHING.map(([folder, label, group, line, icon, added, open, inside]) => ({
    href: addressOf(folder),
    label,
    group,
    line,
    icon: icon as IconName,
    league: false,
    added,
    open,
    inside,
  })),
];

/** "New" for two weeks after it was added. */
export function isNew(entry: Entry, now: Date): boolean {
  if (entry.added === "") return false;
  const age = now.getTime() - Date.parse(`${entry.added}T00:00:00`);
  return age >= 0 && age < 14 * 86_400_000;
}

/** The pages a question or a word finds, as site search finds them, best first; then those
 * whose name, question or group holds every typed word. */
export function matching(typed: string, entries: readonly Entry[] = ENTRIES): readonly Entry[] {
  const places = PLACES.filter((place) => entries.some((e) => e.href === place.href));
  const found = find(typed, places).flatMap(({ href }) => entries.filter((e) => e.href === href));
  const asked = typed.toLowerCase().split(/\s+/).filter(Boolean);
  const said = entries.filter((entry) => {
    const text = `${entry.label} ${entry.line} ${entry.group}`.toLowerCase();
    return asked.every((word) => text.includes(word));
  });
  return [...new Set([...found, ...said])];
}
