/** What the sample league (/app/sample/) has, for the pages that link to it without
 * loading it. */

/** The pages under More that the sample has answers for. */
export const SAMPLE_PAGES: ReadonlySet<string> = new Set([
  "standings",
  "power",
  "odds",
  "story",
  "history",
  "players",
  "rosters",
  "weekly",
  "prizes",
]);

/** The address part for "Your Sunday", which is a page of its own over the sample. */
export const SAMPLE_SUNDAY = "your-sunday";

/** The League tabs a sample address can name: its main tabs and those pages' own names. */
export const SAMPLE_TABS: ReadonlySet<string> = new Set([
  "week",
  "lineup",
  "waivers",
  "trade",
  "standings",
  "power",
  "odds",
  "week-recap",
  "league-history",
  "players",
  "all-rosters",
  "week-by-week",
  "prizes",
]);

/** The sample league, on `tab` where it has that tab. */
export const sampleAddress = (tab: string | null | undefined): string =>
  typeof tab === "string" && SAMPLE_TABS.has(tab) ? `/app/sample/#${tab}` : "/app/sample/";
