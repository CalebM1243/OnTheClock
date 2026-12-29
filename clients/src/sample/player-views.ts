/** Every invented player's page and the list of all of them, built from his season in
 * league/players.ts. The numbers are the ones the other pages show. */
import type { PlayerListOut, PlayerRowOut, PlayerView, WaiverPlayer } from "../core/api.gen";
import { people, teamNames, type SamplePlayer } from "./league/players";

const WEEK = 10;
/** The weeks after this one that trades and waivers count. */
const LEFT = 8;
const MINE = 1;
const PER_PAGE = 50;
const READ_AT = "2026-11-10T15:30:00Z";
const SUNDAY = "2026-11-15T18:00:00Z";

const round = (x: number): number => Math.round(x * 10) / 10;
const sum = (list: readonly number[]): number => list.reduce((a, b) => a + b, 0);
const total = (p: SamplePlayer): number => round(sum(p.points));
const ahead = (p: SamplePlayer): number => round(p.perGame * LEFT);
const ownerName = (p: SamplePlayer): string | null =>
  p.owner === null ? null : (teamNames[p.owner - 1] ?? null);
const statusOf = (p: SamplePlayer): "yours" | "free" | "taken" =>
  p.owner === null ? "free" : p.owner === MINE ? "yours" : "taken";

const waiverPlayer = (p: SamplePlayer): WaiverPlayer => ({
  playerId: p.id,
  name: p.name,
  position: p.position,
  team: p.team,
  injury: p.injury,
  updatedAt: null,
  averaged: false,
  counted: null,
  statusChanged: false,
  perGame: p.perGame,
  projected: p.projected,
});

/** This week, then the eight after it, which add up to what trades count. */
const weeksAhead = (p: SamplePlayer): { week: number; points: number }[] =>
  Array.from({ length: LEFT + 1 }, (_, i) => ({
    week: WEEK + i,
    points: i === 0 ? p.projected : p.perGame,
  }));

/** His page, or nothing for a player the sample hasn't got. */
export function playerView(id: string): PlayerView | undefined {
  const p = people.find((one) => one.id === id);
  if (p === undefined) return undefined;
  const same = people.filter((one) => one.position === p.position);
  const off = p.opponent === null;
  const played = p.points.length;
  return {
    playerId: p.id,
    who: { name: p.name, position: p.position, team: p.team },
    status: statusOf(p),
    owner: ownerName(p),
    closed: null,
    bodyPart: null,
    byeWeek: off ? WEEK : null,
    games: p.points.map((points, i) => ({ week: i + 1, points, bye: false })),
    season: {
      games: played,
      points: total(p),
      perGame: round(total(p) / played),
      rank: 1 + same.filter((one) => total(one) > total(p)).length,
      ranked: same.length,
    },
    restPoints: ahead(p),
    restWeeks: LEFT,
    opponents: p.opponent === null ? {} : { [WEEK]: p.opponent },
    matchup:
      p.opponent === null
        ? null
        : {
            opponent: p.opponent.replace(/^(vs|@) /, ""),
            home: p.opponent.startsWith("vs"),
            kickoff: SUNDAY,
            started: false,
            over: false,
            scored: null,
            scoredAt: null,
          },
    ahead: {
      addable: p.owner === null ? "claim" : null,
      inReserve: false,
      laterWeeksSource: "sample",
      thisWeekSource: "sample",
      notes: [],
      owner: ownerName(p),
      player: waiverPlayer(p),
      projectionsAt: READ_AT,
      status: statusOf(p),
      week: WEEK,
      weeks: weeksAhead(p),
    },
  };
}

function row(p: SamplePlayer, weeks: readonly number[]): PlayerRowOut {
  const points = round(sum(weeks.map((w) => p.points[w - 1] ?? 0)));
  return {
    playerId: p.id,
    name: p.name,
    position: p.position,
    team: p.team,
    injury: p.injury,
    bye: p.opponent === null ? WEEK : null,
    games: weeks.length,
    points,
    perGame: round(points / weeks.length),
    expected: ahead(p),
    owner: ownerName(p),
    status: statusOf(p),
    addable: p.owner === null ? "claim" : null,
    use: null,
  };
}

type Sort = (a: PlayerRowOut, b: PlayerRowOut) => number;
const most =
  (of: (r: PlayerRowOut) => number | null): Sort =>
  (a, b) =>
    (of(b) ?? 0) - (of(a) ?? 0);
const SORTS: Readonly<Record<string, Sort>> = {
  points: most((r) => r.points),
  per_game: most((r) => r.perGame),
  ahead: most((r) => r.expected),
  name: (a, b) => a.name.localeCompare(b.name),
};

/** All players: the whole season, the last four weeks or the last one. */
export function playerList(query: URLSearchParams): PlayerListOut {
  const over = query.get("over") ?? "season";
  const position = query.get("position");
  const page = Number(query.get("page") ?? "1");
  const last = WEEK - 1;
  const first = over === "1" ? last : over === "4" ? last - 3 : 1;
  const weeks = Array.from({ length: last - first + 1 }, (_, i) => first + i);
  const sort = SORTS[query.get("sort") ?? "points"] ?? most((r) => r.points);
  const rows = people
    .filter((p) => position === null || p.position === position)
    .filter((p) => query.get("who") !== "free" || p.owner === null)
    .map((p) => row(p, weeks))
    .sort(sort);
  return {
    week: WEEK,
    weeks: last,
    firstWeek: first,
    page,
    total: rows.length,
    more: page * PER_PAGE < rows.length,
    hidden: 0,
    scored: true,
    players: rows.slice((page - 1) * PER_PAGE, page * PER_PAGE),
  };
}
