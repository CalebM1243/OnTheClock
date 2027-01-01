/** What a correction says in words (#2220). */
import type {
  CorrectedPlayer,
  EspnChange,
  EspnPlayerChange,
  EspnSide,
  MatchupChange,
} from "../core/api.gen";

export const NONE_YET = "None so far. They usually come by Thursday.";
export const FIRST_ONES = "The first ones come in September, after week 1.";

/** What to say when no week has been kept yet: from February to September, the first
 * game's week is still to come or still being played. */
export function noneKept(now: Date): string {
  const month = now.getMonth();
  return month >= 1 && month <= 8 ? FIRST_ONES : NONE_YET;
}
export const NO_COPY =
  "We have no copy of this week from its Tuesday, so we can't say what changed.";
export const ESPN_MAY_DIFFER = "These are Sleeper's numbers. ESPN may differ.";

/** Sleeper's names for the stats people know. The rest (bands and bonuses that follow from
 * these) aren't listed; the points say what they did. */
const STATS: Readonly<Record<string, string>> = {
  pass_yd: "Passing yards",
  pass_td: "Passing touchdowns",
  pass_int: "Interceptions thrown",
  pass_2pt: "Two-point passes",
  rush_yd: "Rushing yards",
  rush_td: "Rushing touchdowns",
  rush_2pt: "Two-point runs",
  rec: "Catches",
  rec_yd: "Receiving yards",
  rec_td: "Receiving touchdowns",
  rec_2pt: "Two-point catches",
  fum_lost: "Fumbles lost",
  sack: "Sacks",
  int: "Interceptions",
  fum_rec: "Fumbles recovered",
  ff: "Forced fumbles",
  def_td: "Defensive touchdowns",
  safe: "Safeties",
  pts_allow: "Points allowed",
  yds_allow: "Yards allowed",
  fgm: "Field goals",
  fgm_yds: "Field goal yards",
  xpm: "Extra points",
};

const plain = (value: number): string => String(Math.round(value * 100) / 100);
const points = (value: number): string => value.toFixed(Math.abs(value * 10) % 1 > 0.001 ? 2 : 1);

export function statLines(player: CorrectedPlayer): readonly string[] {
  return player.stats.flatMap(({ stat, before, after }) => {
    const name = STATS[stat];
    return name === undefined ? [] : [`${name}: ${plain(before)} → ${plain(after)}`];
  });
}

export function pointsLine(player: CorrectedPlayer): string {
  return `${points(player.before)} → ${points(player.after)} points`;
}

function result(mine: number, theirs: number): "won" | "lost" | "tied" {
  if (Math.abs(mine - theirs) < 0.005) return "tied";
  return mine > theirs ? "won" : "lost";
}

function moved(whose: string, before: number, after: number): string[] {
  return Math.abs(after - before) < 0.005
    ? []
    : [`${whose} score went from ${points(before)} to ${points(after)}.`];
}

/** "Your score went from 118.2 to 116.2. You still won by 3.2." */
export function matchupWords(change: MatchupChange): string {
  const { before, after, opponentBefore, opponentAfter } = change;
  const said = moved("Your", before, after);
  if (typeof opponentBefore !== "number" || typeof opponentAfter !== "number") {
    return said.join(" ");
  }
  said.push(...moved("Their", opponentBefore, opponentAfter));
  const now = result(after, opponentAfter);
  const was = result(before, opponentBefore);
  const by = points(Math.round(Math.abs(after - opponentAfter) * 100) / 100);
  const outcome = now === "tied" ? "tied" : `${now} by ${by}`;
  if (now === was) {
    said.push(now === "tied" ? "It is still a tie." : `You still ${outcome}.`);
  } else {
    const first = was === "tied" ? "It was a tie" : `You had ${was}`;
    said.push(`${first}; now you ${outcome}.`);
  }
  return said.join(" ");
}

const scoreMoved = (side: EspnSide): boolean => Math.abs(side.after - side.before) >= 0.05;

/** "You still won." or "You had won; now you lost.", from your side of the matchup. */
function yourOutcome(mine: EspnSide, theirs: EspnSide): string {
  const was = result(mine.before, theirs.before);
  const now = result(mine.after, theirs.after);
  if (was === now) return now === "tied" ? "It is still a tie." : `You still ${now}.`;
  return `${was === "tied" ? "It was a tie" : `You had ${was}`}; now you ${now}.`;
}

function theirOutcome(home: EspnSide, away: EspnSide): string {
  const now = result(home.after, away.after);
  if (now === "tied") return `${home.name} and ${away.name} are now tied.`;
  const [winner, loser] = now === "won" ? [home, away] : [away, home];
  return `${winner.name} now beats ${loser.name}.`;
}

/** "Week 16: ESPN changed your score from 118.2 to 116.2. You still won." A commissioner
 * can change a score by hand, so it was changed "on ESPN", never "by the NFL". */
export function espnWords(change: EspnChange): string {
  const { home, away } = change;
  const sides = away === null ? [home] : [home, away];
  const mine = sides.find((side) => side.mine);
  const ordered = mine === undefined ? sides : [mine, ...sides.filter((side) => side !== mine)];
  const said = ordered.filter(scoreMoved).map((side) => {
    const whose = side.mine ? "your" : `${side.name}’s`;
    return `ESPN changed ${whose} score from ${points(side.before)} to ${points(side.after)}.`;
  });
  if (away !== null) {
    const other = mine === home ? away : home;
    if (mine !== undefined) said.push(yourOutcome(mine, other));
    else if (change.winnerChanged) said.push(theirOutcome(home, away));
  }
  return `Week ${change.week}: ${said.join(" ")}`;
}

export const espnPlayerLine = (player: EspnPlayerChange): string =>
  `${player.name}: ${plain(player.before)} to ${plain(player.after)}.`;
