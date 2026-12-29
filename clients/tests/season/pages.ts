/** Every page the short season opens besides the four tabs. The pages under More come from
 * the pages' own files (league/pages/), so a new one is walked by itself. A line here says
 * when the More list has no row for a page, and why; a page with no line must always have
 * one. */
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

type MoreId = string;

const FILES = join(dirname(fileURLToPath(import.meta.url)), "../../src/league/pages");
/** Each page's file, by name: what the app's own list is made from. */
const MORE: Readonly<Record<MoreId, { readonly id: string; readonly label: string }>> =
  Object.fromEntries(
    readdirSync(FILES)
      .filter((name) => name.endsWith(".json"))
      .map((name) => [
        name.slice(0, -".json".length),
        JSON.parse(readFileSync(join(FILES, name), "utf8")) as { id: string; label: string },
      ]),
  );

/** Which part of the year a moment is in. */
export type When = "before" | "season" | "over";

/** Why the More list has no row for the page at `when`; `undefined`: it must have one. */
export type Absent = (when: When) => string | undefined;

const never =
  (why: string): Absent =>
  () =>
    why;

/** Rows that may go once the app has read enough to know better, and why. */
export const MAY_GO: Readonly<Record<string, string>> = {
  history: "a league with one season has no history: the row goes once that is known",
};

/** Only the exceptions: every other page must have a row. */
export const UNDER_MORE: Readonly<Record<string, Absent>> = {
  players: never("opened from Waivers, not from More"),
  who: never("only a guillotine league has it; this one is head-to-head"),
  weeks: (when) =>
    when === "over" ? "no weeks are left once the season is over (issue #2500)" : undefined,
  compare: never("opened from a team's view, not from More"),
  roster: never("only a dynasty league has it; this one is redraft"),
};

/** Pages that are not under More and still say what week it is. */
export const ELSEWHERE: readonly (readonly [label: string, path: string])[] = [
  ["Your leagues", "/app/league/#leagues"],
  ["Your players", "/app/league/#your-players"],
  ["Handcuffs", "/app/handcuffs/"],
];

export interface MorePage {
  readonly id: MoreId;
  /** The page's address under `#`, and its name as the app writes it. */
  readonly hash: string;
  readonly label: string;
}

export const MORE_PAGES: readonly MorePage[] = Object.entries(MORE).map(([id, page]) => ({
  id,
  hash: page.id,
  label: page.label,
}));

/** Lines above for pages the app no longer has. */
export function unlisted(
  pages: readonly { readonly id: string }[] = MORE_PAGES,
  lines: Readonly<Record<string, Absent>> = UNDER_MORE,
): string[] {
  const ids = pages.map((page) => page.id);
  return Object.keys(lines)
    .filter((id) => !ids.includes(id))
    .map((id) => `tests/season/pages.ts has a line for "${id}", which the app has not`);
}

/** Rows only a Sleeper league has: ESPN sends no other team's claims. */
export const SLEEPER_ONLY: ReadonlySet<string> = new Set<MoreId>(["claims", "past-drafts"]);

/** What is wrong with the rows of the More list (`rows`: their names) at `when`. */
export function rowFaults(rows: readonly string[], when: When, espn = false): string[] {
  return MORE_PAGES.flatMap(({ id, label }) => {
    const why =
      espn && SLEEPER_ONLY.has(id) ? "only a Sleeper league has it" : UNDER_MORE[id]?.(when);
    const listed = rows.includes(label);
    if (!listed && why === undefined && !(id in MAY_GO)) return [`More has no row for ${label}`];
    return listed && why !== undefined ? [`More lists ${label}, but pages.ts says: ${why}`] : [];
  });
}
