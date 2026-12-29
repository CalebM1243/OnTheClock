/** The code of each page under More: a script of its own, fetched when that page is opened and
 * not before (more-loader.tsx), so the four tabs open without any of them (issue #1072) and
 * one page doesn't cost the others. This module holds only how to fetch each, and every
 * page's styles: a page may use a class another page's file defines, so those arrive
 * together, with the first page opened. A page adds itself with pages/<page>.ts. */
import type { MoreId } from "./more-meta";
import type { LeagueTab } from "./types";

interface PageModule {
  readonly css: string;
  readonly load: () => Promise<LeagueTab>;
}

const FILES: Readonly<Record<string, PageModule>> = import.meta.glob("./pages/*.ts", {
  eager: true,
});

const PAGES: readonly (readonly [MoreId, PageModule])[] = Object.entries(FILES).map(
  ([file, page]) => [file.slice(file.lastIndexOf("/") + 1, -".ts".length), page],
);

export const PAGE_CODE: Readonly<Record<MoreId, PageModule["load"]>> = Object.fromEntries(
  PAGES.map(([key, page]) => [key, page.load]),
);

/** Each page's own, by the page. */
export const MORE_STYLES: Readonly<Record<MoreId, string>> = Object.fromEntries(
  PAGES.map(([key, page]) => [key, page.css]),
);

export const MORE_CSS = Object.values(MORE_STYLES).join("");
