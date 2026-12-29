/**
 * What this page says about each site's own automatic picking, in our words.
 *
 * Read on 2026-12-29 from the sites' public help:
 * - Sleeper: https://support.sleeper.com/en/articles/4038850 (queue first, then a high
 *   ranked player at a needed position) and .../4268342 (no rankings to set; the queue is
 *   in the draft room once the draft has an order and a date).
 * - ESPN: https://support.espn.com/hc/en-us/articles/360000137872 (a position for each
 *   round, least and most of each position, until one hour before; with nothing set, the
 *   best left by its rankings) and .../360046492471 (rankings are edited on the website).
 */
export interface SiteWords {
  readonly name: "ESPN" | "Sleeper";
  readonly list: string;
  readonly how: string;
  readonly nothing: string;
}

export const SITES: Readonly<Record<"espn" | "sleeper", SiteWords>> = {
  sleeper: {
    name: "Sleeper",
    list: "Your queue",
    how:
      "Open your league's draft room and add these players to your queue, top to bottom. " +
      "The queue can be filled once the draft has an order and a date.",
    nothing:
      "If your time runs out, Sleeper picks for you. With an empty queue it takes a highly " +
      "ranked player at a position you still need.",
  },
  espn: {
    name: "ESPN",
    list: "Your rankings",
    how:
      "On ESPN's website, open your team and edit your draft strategy. Put these players at " +
      "the top of your rankings, in this order.",
    nothing:
      "ESPN picks for you. With nothing changed it takes the best player left by its own " +
      "rankings in every round.",
  },
};
