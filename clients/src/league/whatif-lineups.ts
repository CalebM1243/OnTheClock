/**
 * The season with best lineups (issue #2303): each team's best score of a week in place of
 * the one it set, for your team alone or for everyone. From the season card's figures. A
 * best lineup is hindsight.
 */
import type { TransactionCard, WhatIfGameOut, WhatIfOut } from "../core/api.gen";
import { teamLabel } from "./names";
import { seasonGames, type SeasonGame } from "./season-games";
import { record, standings, type Standing } from "./whatif-standings";

export type Whose = "mine" | "all";

export interface Flip {
  readonly week: number;
  readonly scored: number;
  readonly best: number;
  readonly against: number;
  /** What the week comes to with the best lineups. */
  readonly result: "W" | "L" | "T";
}

export interface Lineups {
  /** The season as it was, shaped as the trades' page reads it. */
  readonly season: WhatIfOut;
  readonly real: readonly Standing[];
  readonly now: readonly Standing[];
  /** The person's weeks whose result changes. */
  readonly flips: readonly Flip[];
}

type Bests = ReadonlyMap<string, number>;

const resultOf = (a: number, b: number): Flip["result"] =>
  Math.abs(a - b) < 0.005 ? "T" : a > b ? "W" : "L";

/** Each pair once, in the regular weeks. */
function gamesOf(all: ReadonlyMap<number, readonly SeasonGame[]>, weeks: ReadonlySet<number>) {
  const games: WhatIfGameOut[] = [];
  for (const [team, list] of all)
    for (const g of list)
      if (weeks.has(g.week) && team < g.opponent)
        games.push({
          week: g.week,
          home: team,
          homeScore: g.points,
          away: g.opponent,
          awayScore: g.against,
        });
  return games;
}

/** The real season from the card's weekly figures. */
function seasonOf(card: TransactionCard, weeks: ReadonlySet<number>): WhatIfOut | null {
  const all = seasonGames(card.regret);
  const games = gamesOf(all, weeks);
  if (games.length === 0) return null;
  const teams = [...all.keys()];
  const played = new Set(games.flatMap((g) => [`${g.home}:${g.week}`, `${g.away}:${g.week}`]));
  const byes = (card.regret?.teams ?? []).flatMap((t) =>
    t.weeks
      .filter((w) => weeks.has(w.week) && !played.has(`${t.team}:${w.week}`))
      .map((w) => ({ team: t.team, week: w.week, score: w.actual })),
  );
  return {
    teams,
    games,
    trades: [],
    cells: [],
    playoffTeams: card.whatif?.playoffTeams ?? null,
    regularWeeks: card.whatif?.regularWeeks ?? Math.max(...weeks) + 1,
    ...(card.luck?.medianGame === true ? { median: { weeks: [...weeks], byes } } : {}),
  };
}

function withBest(season: WhatIfOut, best: Bests): WhatIfOut {
  const at = (team: number, week: number, score: number): number =>
    best.get(`${team}:${week}`) ?? score;
  const median = season.median;
  return {
    ...season,
    games: season.games.map((g) => ({
      ...g,
      homeScore: at(g.home, g.week, g.homeScore),
      awayScore: at(g.away, g.week, g.awayScore),
    })),
    ...(median === undefined
      ? {}
      : {
          median: {
            ...median,
            byes: median.byes.map((b) => ({ ...b, score: at(b.team, b.week, b.score) })),
          },
        }),
  };
}

function flipsOf(season: WhatIfOut, other: WhatIfOut, mine: number): Flip[] {
  const flips: Flip[] = [];
  season.games.forEach((game, i) => {
    const changed = other.games[i];
    if (changed === undefined || (game.home !== mine && game.away !== mine)) return;
    const home = game.home === mine;
    const scored = home ? game.homeScore : game.awayScore;
    const best = home ? changed.homeScore : changed.awayScore;
    const against = home ? changed.awayScore : changed.homeScore;
    const was = resultOf(scored, home ? game.awayScore : game.homeScore);
    const result = resultOf(best, against);
    if (was !== result) flips.push({ week: game.week, scored, best, against, result });
  });
  return flips.sort((a, b) => a.week - b.week);
}

/** `null` without opponents or a played week. */
export function lineupsOf(card: TransactionCard, whose: Whose): Lineups | null {
  const weeks = new Set(card.luck?.weeks);
  const season = seasonOf(card, weeks);
  if (season === null) return null;
  const best = new Map<string, number>();
  for (const team of card.regret?.teams ?? [])
    if (whose === "all" || team.team === card.mine)
      for (const week of team.weeks) best.set(`${team.team}:${week.week}`, week.best);
  const other = withBest(season, best);
  return {
    season,
    real: standings(season, new Set()),
    now: standings(other, new Set()),
    flips: card.mine === undefined ? [] : flipsOf(season, other, card.mine),
  };
}

/** What it comes to, in a sentence. */
export function lineupFinding(card: TransactionCard, found: Lineups, whose: Whose): string {
  const start = whose === "all" ? "With everyone's best lineup" : "With your best lineup";
  const row = found.now.find((r) => r.team === card.mine);
  const was = found.real.find((r) => r.team === card.mine);
  if (row === undefined || was === undefined) return `${start} every week, ${others(card, found)}`;
  const spot =
    row.playoffs === was.playoffs
      ? ""
      : row.playoffs
        ? ", and in the playoffs"
        : ", and out of the playoffs";
  if (record(row) === record(was))
    return `${start} every week, your record would still be ${record(was)}${spot}.`;
  return `${start} every week: ${record(row)}, not ${record(was)}${spot}.`;
}

/** With no team of your own: who would have moved. */
function others(card: TransactionCard, found: Lineups): string {
  const into = found.now.filter(
    (row) => row.playoffs && found.real.find((r) => r.team === row.team)?.playoffs === false,
  );
  if (into.length === 0) return "the same teams would make the playoffs.";
  const names = into.map((r) => teamLabel(card.teamNames, r.team)).join(" and ");
  return `${names} would be in the playoffs.`;
}
