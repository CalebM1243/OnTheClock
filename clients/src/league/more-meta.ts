/** What the League page needs to know about each page under More before that page's code
 * has loaded. Each page says it in its own file, pages/<page>.json (docs/DESIGN-SYSTEM.md,
 * "A new League page"). Ids never change, so alert links keep working. */
import type { MoreMeta } from "../site/league-row-lists.mjs";
import { META } from "../site/league-meta-rows";

/** A page under More, by its file's name in pages/. */
export type MoreId = string;

export const MORE: Readonly<Record<MoreId, MoreMeta>> = META;

/** One page's facts. A name with no file is a mistake in the code, said at once. */
export function meta(page: MoreId): MoreMeta {
  const found = MORE[page];
  if (found === undefined) throw new Error(`no page under More is called ${page}`);
  return found;
}
