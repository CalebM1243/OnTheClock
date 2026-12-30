/**
 * What's new, in plain words: the one list behind /app/new/. A change people will notice adds
 * its own file in whats-new/ (docs/BACKLOG.md), so two pull requests never write to the same
 * place. The file is named `YYYY-MM-DD-HHMM-a-few-words.json`, the day it went in and the
 * time (UTC) it was written, and holds `title`, `text`, `href`, `big` if it is and `group` if
 * the address doesn't say it (`groupOf`), `adds` if it adds a page, and
 * `page` if site search is to call that page new. One that
 * is `big` also puts its day in `BIG_NEWS` (whats-new.ts), which is all that the other pages
 * load of it.
 * Every line follows docs/CLAIMS.md. No version numbers and no fixes nobody noticed.
 */
export const GROUPS = ["Your league", "Players", "NFL", "Draft", "Alerts", "Small things"] as const;
export type Group = (typeof GROUPS)[number];

export interface WhatsNew {
  /** The day it went in, as YYYY-MM-DD. */
  readonly date: string;
  /** When it was written, from the file's name (ISO, UTC). */
  readonly at?: string;
  /** Six words at most. */
  readonly title: string;
  /** One sentence. */
  readonly text: string;
  readonly href: string;
  /** One of the week's best: a card at the top of the page, the dot beside Account and
   * "New" beside its page in site search, each for two weeks. */
  readonly big?: boolean;
  readonly group?: Group;
  /** It adds a page: listed in full, where a change to an old page is folded away. */
  readonly adds?: boolean;
  /** A page it adds, as site search knows it: "New" beside that page's name for two weeks. */
  readonly page?: string;
}

/** One file of whats-new/: the day comes from its name. */
export type WhatsNewFile = Omit<WhatsNew, "date" | "at">;

export const FILE_NAME = /\/(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})-[a-z0-9-]+\.json$/;

/** The files as the list: newest first by their names. */
export function newestFirst(files: Readonly<Record<string, WhatsNewFile>>): readonly WhatsNew[] {
  return Object.entries(files)
    .sort(([a], [b]) => (a < b ? 1 : -1))
    .map(([path, held]) => {
      const [, date, hour, minute] = FILE_NAME.exec(path) ?? [];
      if (date === undefined) throw new Error(`not a What's new file name: ${path}`);
      return { date, at: `${date}T${hour}:${minute}:00Z`, ...held };
    });
}

export const WHATS_NEW_FILES = import.meta.glob<WhatsNewFile>("./whats-new/*.json", {
  eager: true,
  import: "default",
});

/** The pages of each group, by their folders; the rest are "Small things". */
const PAGES: readonly (readonly [Group, string])[] = [
  ["Your league", "league guillotine career season yearbook record sunday sunday-plan team-names"],
  [
    "Players",
    "rankings start trending roles touchdowns near-the-goal steady leaders corrections " +
      "trade-chart trade-check player-stats seasons ages with-without how-long-out season-values " +
      "handcuffs streamers injuries today who-is-it",
  ],
  [
    "NFL",
    "teams schedule standings nfl-playoffs offenses depth-watch moves outlook preseason " +
      "milestones picks playoff-pool survivor",
  ],
  [
    "Draft",
    "board practice cheatsheet scouting keepers rewind dynasty draft-order host away hindsight " +
      "draft-class rookies this-or-that rounds next-season scoring try",
  ],
];

/** Where a change is listed: as its file says, else by the page it opens. */
export function groupOf(entry: WhatsNew): Group {
  if (entry.group !== undefined) return entry.group;
  const { href } = entry;
  if (href.includes("#alert")) return "Alerts";
  if (href.includes("#nfl")) return "NFL";
  if (/^\/app\/(#|$)/.test(href)) return "Draft";
  const folder = /^\/app\/([^/]+)\//.exec(href)?.[1] ?? "";
  return PAGES.find(([, folders]) => folders.split(" ").includes(folder))?.[0] ?? "Small things";
}

const DAY_MS = 86_400_000;

/** How many days ago it went in, by the reader's own calendar; 0 is today. */
export function daysAgo(entry: WhatsNew, now: Date): number {
  const then = new Date(entry.at ?? `${entry.date}T12:00:00Z`);
  const day = (at: Date): number => Date.UTC(at.getFullYear(), at.getMonth(), at.getDate());
  return Math.max(0, Math.round((day(now) - day(then)) / DAY_MS));
}

/** Newest first. */
export const WHATS_NEW: readonly WhatsNew[] = newestFirst(WHATS_NEW_FILES);
