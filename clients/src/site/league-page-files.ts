/** Every League page's own file, for the source forms of `league-*-rows.ts`. */
import type { LeaguePage } from "./league-row-lists.mjs";

const FILES: Readonly<Record<string, Omit<LeaguePage, "key">>> = import.meta.glob(
  "../league/pages/*.json",
  { eager: true, import: "default" },
);

export const LEAGUE_PAGES: readonly LeaguePage[] = Object.entries(FILES).map(([file, page]) => ({
  ...page,
  key: file.slice(file.lastIndexOf("/") + 1, -".json".length),
}));
