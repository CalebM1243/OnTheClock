/** A page under More in a league with no week played: nothing is wrong, so no red error.
 * One sentence on what the page will show, and the way to the first tab (issue #1403). */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import { Empty } from "../site/Empty";
import { MoreHome } from "./more-home";
import type { MORE } from "./more-meta";

/** "Who's left" and "NFL games" are not here: they read this week, not the weeks played. Nor are a
 * dynasty roster, the weeks ahead, the league's rules and everyone's rosters: they hold whatever has been played.
 * "All players" says it in its own words. */
type LookBack = Exclude<
  keyof typeof MORE,
  "nfl" | "hurt" | "who" | "roster" | "players" | "weeks" | "rules" | "prizes" | "rosters"
>;

const WILL_SHOW: Readonly<Record<LookBack, string>> = {
  compare: "This page will put two teams side by side.",
  allowed: "This page will show what each defense has given up to each position.",
  standings: "This page will show every team's record and points.",
  weekly: "This page will play the season's table back, week by week.",
  odds: "This page will show each team's chances of making the playoffs.",
  power: "This page will rank your league's teams by how they have played.",
  luck: "This page will show which teams the schedule has helped and hurt.",
  injuries: "This page will show the points each team lost to players out hurt.",
  rivalries: "This page will show every pair of teams' head-to-head record.",
  history: "This page will list your league's champions and all-time records.",
  records: "This page will keep your league's record book.",
  claims: "This page will show who won each waiver claim in your league.",
  built: "This page will add up where each team's points came from.",
  awards: "This page will keep each team's weekly awards.",
  moves: "This page will grade your league's trades and pickups.",
  whatif: "This page will show the standings as if the trades never happened.",
  story: "This page will tell the story of each week, with a text for your group chat.",
  regret: "This page will show the points each team left on its bench.",
  recap: "This page will hand out your season's awards.",
  stars: "This page will name the best starter at every spot, and who started him.",
  managers: "This page will show how each manager trades and picks up players.",
  draft: "This page will grade each draft pick against what the player scored.",
};

export function BeforeWeekOne(props: {
  readonly page: LookBack;
  /** The answer's sentence: a league that starts after week 1 names its week in it. */
  readonly message: string;
}): JSX.Element {
  const home = useContext(MoreHome);
  const week = /once week (\d{1,2}) has been played/.exec(props.message)?.[1] ?? "1";
  const open = home?.onOpenTab;
  return (
    <Empty
      heading={`Starts with week ${week}`}
      {...(open === undefined
        ? {}
        : {
            action: {
              label: `Go to ${home?.firstTab ?? "This week"}`,
              onClick: () => open("week"),
            },
          })}
    >
      {WILL_SHOW[props.page]}
    </Empty>
  );
}
