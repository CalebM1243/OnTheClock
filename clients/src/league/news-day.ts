/**
 * How your own last week ended (issue #1475): the part every League page carries. It knows
 * the days there can be anything to say; the reading and the words (last-week.ts) are
 * loaded on those days only.
 */
import { useEffect, useState } from "preact/hooks";

import type { Asked, LastWeek } from "./last-week";

/** Weeks end on Monday night and the next starts on Thursday (now and then on Wednesday),
 * US Eastern time. */
export const newsDay = (now: number): boolean =>
  /^(Tue|Wed|Thu)/.test(
    new Date(now).toLocaleDateString("en-US", { timeZone: "America/New_York", weekday: "short" }),
  );

/** What is shown of it: the line, or that its place is to be held because one is likely
 * on the way (a news day, and a week has been played: `week` is the one now being played). */
export function lastShown(
  last: LastWeek | null | undefined,
  now: number,
  week: number | undefined,
): { readonly last: LastWeek | null; readonly lastComing: boolean } {
  return {
    last: last ?? null,
    lastComing: last === undefined && newsDay(now) && (week ?? 0) >= 2,
  };
}

/** Never throws; `null` when there is nothing certain to say. */
export async function askLastWeek(asked: Asked, now: () => number): Promise<LastWeek | null> {
  if (!newsDay(now())) return null;
  // A script that did not arrive: the page does without the line.
  return import("./last-week").then((code) => code.loadLastWeek(asked, now)).catch(() => null);
}

/** What was read while the site is open, so a second visit draws the row at once. */
const known = new Map<string, LastWeek | null>();

export const forgetLastWeek = (): void => known.clear();

/** This week's own read of it, after the page's own answers are in (`ready`). `undefined`
 * while nothing is known yet. */
export function useLastWeek(
  asked: Asked,
  ready: boolean,
  now: () => number,
): LastWeek | null | undefined {
  const key = [asked.serverUrl, asked.token, asked.platform, asked.leagueId, asked.username].join(
    " ",
  );
  const [found, setFound] = useState<[string, LastWeek | null]>();
  useEffect(() => {
    let live = true;
    if (ready)
      void askLastWeek(asked, now).then((last) => {
        // An answer that was lost doesn't take away one that was had.
        if (last !== null || !known.get(key)) known.set(key, last);
        if (live) setFound([key, known.get(key) ?? null]);
      });
    return () => {
      live = false;
    };
  }, [key, ready]);
  const last = found?.[0] === key ? found[1] : known.get(key);
  // A page left open past kickoff drops the line on its next drawing.
  return last && now() >= last.until ? null : last;
}
