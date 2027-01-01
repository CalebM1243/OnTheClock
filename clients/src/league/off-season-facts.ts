/** What a finished season comes to for one team: how it ended, its record, and the one
 * number each look-back page has for it. From answers those pages already read. */
import type { PlayoffOdds, TransactionCard, WeekStory } from "../core/api.gen";
import { ordinal } from "../core/format";
import { teamLabel } from "./names";
import { roundText } from "./oddsChart";

export interface Champion {
  readonly team: number;
  readonly name: string;
}

export interface MySeason {
  readonly team: number;
  readonly name: string;
  /** "Champion", "Out in the semifinals", "Missed the playoffs"; null: not known. */
  readonly finish: string | null;
  /** "8-6" or "8-6-1". */
  readonly record: string | null;
  /** Wins above what the scores earned. */
  readonly luck: number | null;
  /** Points left on the bench, and the losses a better lineup would have won. */
  readonly bench: { readonly points: number; readonly losses: number } | null;
  /** What the trades and pickups added. */
  readonly moves: { readonly points: number; readonly count: number } | null;
}

export function championOf(odds: PlayoffOdds | null): Champion | null {
  const row = odds?.bracket?.teams.find((t) => t.state === "champion");
  return row === undefined ? null : { team: row.team, name: teamLabel(odds?.teamNames, row.team) };
}

/** How the season ended for one team, once there is a champion. */
export function endOf(odds: PlayoffOdds, team: number): string | null {
  // Nobody has "missed" anything until there is a champion.
  if (championOf(odds) === null) return null;
  const row = odds.bracket?.teams.find((t) => t.team === team);
  if (row === undefined) return null;
  if (row.state === "champion") return "Champion";
  return row.outRound === null ? "Missed the playoffs" : `Out in ${roundText(row.outRound)}`;
}

function recordOf(row: { wins: number; losses: number; ties: number } | undefined): string | null {
  if (row === undefined) return null;
  return [row.wins, row.losses, ...(row.ties > 0 ? [row.ties] : [])].join("-");
}

/** The one number each look-back page has for a team. */
function numbersOf(
  card: TransactionCard | null,
  team: number,
): Pick<MySeason, "record" | "luck" | "bench" | "moves"> {
  const luck = card?.luck?.teams.find((t) => t.team === team);
  // Best ball sets its own lineups: nothing was left on a bench.
  const regret = card?.regret?.bestBall === true ? null : card?.regret;
  const bench = regret?.teams.find((t) => t.team === team);
  const moves = card?.teams.find((t) => t.team === team);
  return {
    record: recordOf(luck),
    luck: luck?.luck ?? null,
    bench: bench === undefined ? null : { points: bench.regret, losses: bench.winsLost },
    moves: moves === undefined ? null : { points: moves.total, count: moves.moves },
  };
}

/** The place in the final standings: by record, then by points scored. */
function placeOf(card: TransactionCard | null, team: number): string | null {
  const rows = card?.luck?.teams ?? [];
  const mine = rows.find((t) => t.team === team);
  if (mine === undefined || rows.length < 2) return null;
  const wins = (t: typeof mine) => t.wins + t.ties / 2;
  const ahead = rows.filter(
    (t) => wins(t) > wins(mine) || (wins(t) === wins(mine) && t.pointsFor > mine.pointsFor),
  );
  return `Finished ${ordinal(ahead.length + 1)} of ${rows.length}`;
}

/** The person's own season; null when neither answer says which team is theirs. A league
 * without playoffs (`noPlayoffs`: the server said so, not merely sent no odds) has its
 * team and its final place from the report card (issue #1409). */
export function mySeason(
  odds: PlayoffOdds | null,
  card: TransactionCard | null,
  noPlayoffs = false,
): MySeason | null {
  const team = odds?.mine ?? card?.mine ?? null;
  if (team === null) return null;
  return {
    team,
    name: teamLabel(odds?.teamNames ?? card?.teamNames, team),
    finish: odds !== null ? endOf(odds, team) : noPlayoffs ? placeOf(card, team) : null,
    ...numbersOf(card, team),
  };
}

/** Your guillotine league's end when nobody outlasted you. */
export const LAST_STANDING = "You won it";

/** A guillotine league's end, from its last week (issue #1618): there is no bracket, so the
 * recap says who is the last one standing and where your team came. */
export interface ChopEnd {
  readonly champion: Champion | null;
  readonly mine: { readonly team: number; readonly name: string; readonly finish: string } | null;
}

export function chopEnd(story: WeekStory): ChopEnd | null {
  if (!story.guillotine) return null;
  const champion = story.champion && { team: story.champion.team, name: story.champion.name };
  const found = story.finishes.find((f) => f.team === story.mine);
  if (found === undefined) return champion === null ? null : { champion, mine: null };
  const finish =
    found.outWeek === null
      ? LAST_STANDING
      : `You finished ${ordinal(found.place)} of ${found.of}, out in week ${found.outWeek}`;
  const name = found.name || teamLabel(undefined, found.team);
  return { champion, mine: { team: found.team, name, finish } };
}

/** The person's season with a guillotine league's own words for how it ended. */
export function withChop(mine: MySeason | null, chop: ChopEnd | null): MySeason | null {
  if (!chop?.mine) return mine;
  const bare = { record: null, luck: null, bench: null, moves: null };
  return { ...bare, ...mine, ...chop.mine };
}

const PRACTICE = "/app/practice/";

/** What is worth doing until kickoff, most useful first. True whichever season's numbers
 * the server has; the pages themselves say which. */
const NEXT_THINGS = [
  {
    icon: "list-ordered",
    name: "Player tiers",
    about: "Players ranked for your scoring",
    href: "/app/board/",
  },
  {
    icon: "clipboard-list",
    name: "Practice draft",
    about: "A whole draft against computer teams",
    href: PRACTICE,
  },
  {
    icon: "clock",
    name: "Draft a past year",
    about: "Any season since 2015, played out",
    href: "/app/past-year/",
  },
  {
    icon: "trophy",
    name: "Best seasons",
    about: "Every year since 1999, in your scoring",
    href: "/app/seasons/",
  },
  {
    icon: "arrow-left-right",
    name: "Who went where",
    about: "Who Sleeper lists somewhere new",
    href: "/app/today/?view=moves",
  },
] as const;

type NextThing = (typeof NEXT_THINGS)[number] | (typeof ROOKIES)[number];

/** A dynasty league drafts rookies: practice can't copy it, and the new players matter most. */
const ROOKIES = [
  {
    icon: "star",
    name: "Rookies",
    about: "Where the new players rank and go",
    href: "/app/rookies/",
  },
  {
    icon: "award",
    name: "Draft class",
    about: "How each rookie measured at the combine",
    href: "/app/draft-class/",
  },
] as const;

export const nextThings = (dynasty: boolean): readonly NextThing[] =>
  dynasty ? [...ROOKIES, ...NEXT_THINGS.filter((thing) => thing.href !== PRACTICE)] : NEXT_THINGS;
