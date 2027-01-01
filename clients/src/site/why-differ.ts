/**
 * Why two pages can show different points for one player (issue #2578): one sentence on each
 * of them, naming the other, and the guide's answer. All here so they can't drift apart.
 */
export const WHY_WEEKS_AHEAD =
  "Defenses and kickers shows Sleeper's projection for each game, so it can differ.";
export const WHY_STREAMERS = "Weeks ahead counts his usual game, so it can differ.";
export const WHY_RANKINGS = "Your Lineup page counts by your league's own rules.";
export const WHY_WAIVERS = "Lineup shows the same average.";

/** The guide's entry (dashboard/guide/index.html, `#differ`), as site search finds it. */
export const WHY_DIFFER = {
  label: "Why two pages can show different points",
  href: "/app/guide/#differ",
  words: "different points numbers don't match which is right",
} as const;
