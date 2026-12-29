/**
 * The pages site search calls "New": those added in the last two weeks. The same days as the
 * `page` of the What's new files (tests/whats-new.test.tsx compares the two), kept here so
 * search doesn't download every entry's words.
 */
import { DOT_DAYS } from "./whats-new";

export interface NewPage {
  readonly date: string;
  readonly page: string;
}

export const ADDED_PAGES: readonly NewPage[] = [
  { date: "2026-12-27", page: "/app/league/#league-history" },
  { date: "2026-12-27", page: "/app/league/#league-rules" },
  { date: "2026-12-27", page: "/app/league/#nfl-games" },
  { date: "2026-12-27", page: "/app/league/#players" },
  { date: "2026-12-29", page: "/app/today/" },
];

const DAY_MS = 86_400_000;

export function newPages(now: Date, pages: readonly NewPage[] = ADDED_PAGES): ReadonlySet<string> {
  return new Set(
    pages
      .filter((one) => now.getTime() - Date.parse(`${one.date}T00:00:00Z`) < DOT_DAYS * DAY_MS)
      .map((one) => one.page),
  );
}
