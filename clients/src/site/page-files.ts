/** Every page's own file, for the source forms of `page-*-rows.ts`. */
import type { Described } from "./page-row-lists.mjs";

const FILES: Readonly<Record<string, Omit<Described, "folder">>> = import.meta.glob(
  ["../dashboard/page.json", "../dashboard/*/page.json"],
  { eager: true, import: "default" },
);

export const PAGES: readonly Described[] = Object.entries(FILES)
  .map(([file, page]) => ({
    ...page,
    folder: /\/dashboard\/(?:([^/]+)\/)?page\.json$/.exec(file)?.[1] ?? "",
  }))
  .sort((a, b) => (a.folder < b.folder ? -1 : 1));
