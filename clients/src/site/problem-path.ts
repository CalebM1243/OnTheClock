/**
 * The part of "Report a problem" every page's footer needs, kept small on purpose (the
 * pages have a size budget): the address of the report page, and which page a footer is
 * on. The fixed list of names and the words for them are in `problem-from.ts`, which only
 * the report page loads; a test checks that every name made here is in that list.
 */
import type { ProblemFrom } from "./problem-from";

/** The folder of a page of the site under `/app/` (`/app/` itself is the draft panel),
 * read from the path only, never the query or the `#` part. It is only letters and hyphens, and the
 * report page turns a name that is not on its list into "other". */
export function fromForPath(pathname: string): string {
  return /^\/app\/([a-z-]+)/.exec(pathname)?.[1] ?? "panel";
}

/** The report page's address from a page of the site (same origin, so a relative path). */
export function problemPath(from: ProblemFrom, extension?: string): string {
  const ask = new URLSearchParams({ from });
  if (extension !== undefined && /^[0-9A-Za-z.]{1,16}$/.test(extension)) ask.set("ext", extension);
  return `/app/problem/?${ask.toString()}`;
}
