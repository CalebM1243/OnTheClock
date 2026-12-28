/** The made-up league of league.ts as an ESPN league: what the extension would send after
 * reading it at one moment, to the same routes and in its own shapes. Same teams, players
 * and scores as the Sleeper league, so what the pages say can be compared. */
import type { HistorySnapshot } from "../../src/core/espn-history.ts";
import type { RivalrySnapshot } from "../../src/core/espn-rivalry.ts";
import type { WaiverSnapshot } from "../../src/core/espn-waivers.ts";
import {
  BENCH,
  LAST_WEEK,
  League,
  MINE,
  PLAYOFF_WEEK,
  rollover,
  SLOTS,
  TEAMS,
  weekAt,
  type Slot,
} from "./league.ts";
import { SEASON, type Injury, type Player, type Position } from "./nfl.ts";
import type { Sleeper } from "./sleeper.ts";

export const ESPN_LEAGUE_ID = "55120027";
export const ESPN_NAME = "Sunday Crew on ESPN";

/** ESPN's proTeamId of each team (adapters/espn/mapping.py, PRO_TEAMS). */
const PRO_TEAM: Record<string, number> = Object.fromEntries(
  (
    "ATL:1 BUF:2 CHI:3 CIN:4 CLE:5 DAL:6 DEN:7 DET:8 GB:9 TEN:10 IND:11 KC:12 LV:13 LAR:14 " +
    "MIA:15 MIN:16 NE:17 NO:18 NYG:19 NYJ:20 PHI:21 ARI:22 PIT:23 LAC:24 SF:25 SEA:26 TB:27 " +
    "WAS:28 CAR:29 JAX:30 BAL:33 HOU:34"
  )
    .split(" ")
    .map((pair) => pair.split(":"))
    .map(([team, id]) => [team as string, Number(id)]),
);

/** ESPN's number for a player. A defense's is below zero. */
export function espnId(player: Player): number {
  if (player.position === "DEF") return -16000 - (PRO_TEAM[player.team] ?? 0);
  return 3_000_000 + Number(player.id);
}

const POSITION_ID: Record<Position, number> = { QB: 1, RB: 2, WR: 3, TE: 4, K: 5, DEF: 16 };
const SLOT_ID: Record<Slot, number> = { QB: 0, RB: 2, WR: 4, TE: 6, FLEX: 23, K: 17, DEF: 16 };
const INJURY: Record<Injury, string> = {
  Questionable: "QUESTIONABLE",
  Out: "OUT",
  IR: "INJURY_RESERVE",
};
const SLOT_COUNTS: Record<string, number> = { "20": BENCH, "21": 1 };
for (const slot of SLOTS) SLOT_COUNTS[SLOT_ID[slot]] = (SLOT_COUNTS[SLOT_ID[slot]] ?? 0) + 1;

/** The stand-in Sleeper league's scoring, by ESPN's stat ids. */
const SCORING = Object.entries({
  3: 0.04, 4: 4, 20: -1, 19: 2, 24: 0.1, 25: 6, 26: 2, 53: 1, 42: 0.1, 43: 6, 44: 2, 72: -2,
  80: 3, 77: 4, 74: 5, 86: 1, 88: -1, 85: -1, 99: 1, 95: 2, 96: 2, 94: 6, 98: 2, 97: 2,
  89: 10, 90: 7, 91: 4, 92: 1, 123: -1, 124: -4,
}).map(([statId, points]) => ({ statId: Number(statId), points })); // prettier-ignore

/** Each team's name as the Sleeper league's pages show it, so the two can be compared: its
 * own team name, or "Team 4" where the manager gave none. */
function teamNames(sleeper: Sleeper): string[] {
  return sleeper.users().map((user, team) => user.metadata.team_name ?? `Team ${team + 1}`);
}

const cents = (x: number) => Math.round(x * 100) / 100;
const numbers = (league: League, ids: readonly (string | null)[]) =>
  ids.flatMap((id) => (id === null ? [] : [espnId(league.player(id))]));
const fullName = (player: Player) =>
  player.position === "DEF" ? `${player.team} D/ST` : `${player.first} ${player.last}`;
const teamIds = Array.from({ length: TEAMS }, (_, team) => team + 1);

function snapshotPlayer(league: League, id: string, at: number) {
  const { nfl } = league;
  const player = league.player(id);
  const week = Math.min(weekAt(nfl, at), LAST_WEEK);
  const status = nfl.injury(player, at);
  const projected = nfl.projection(player, week, at)?.pts_ppr ?? 0;
  const perGame = cents((nfl.seasonProjection(player).pts_ppr ?? 0) / 17);
  const actual = nfl.result(player, week, at)?.pts_ppr;
  return {
    id: espnId(player),
    fullName: fullName(player),
    defaultPositionId: POSITION_ID[player.position],
    proTeamId: PRO_TEAM[player.team] ?? 0,
    injuryStatus: status === null ? "ACTIVE" : INJURY[status],
    projected,
    seasonProjected: cents(perGame * Math.max(0, LAST_WEEK - week + 1)),
    seasonPerGame: perGame,
    ...(actual === undefined ? {} : { actual }),
  };
}

/** Everyone on a roster, and the best of the free players. */
function listed(league: League, rosters: string[][], at: number) {
  const taken = new Set(rosters.flat());
  const locked = (id: string) => {
    const player = league.player(id);
    const kickoff = league.nfl.kickoff(player.team, Math.min(weekAt(league.nfl, at), LAST_WEEK));
    return kickoff !== null && kickoff <= at;
  };
  const free = [...league.ranks.keys()].filter((id) => !taken.has(id)).slice(0, 150);
  return [
    ...rosters.flatMap((roster, team) =>
      roster.map((id) => ({
        ...snapshotPlayer(league, id, at),
        ...(team === MINE ? { rosterLocked: locked(id) } : {}),
      })),
    ),
    ...free.map((id) => ({ ...snapshotPlayer(league, id, at), status: "FREEAGENT" })),
  ];
}

function waiversUpload(sleeper: Sleeper, at: number): WaiverSnapshot {
  const { league } = sleeper;
  const names = teamNames(sleeper);
  const { nfl } = league;
  const period = weekAt(nfl, at);
  const week = Math.min(period, LAST_WEEK);
  const rosters = league.rosters(at);
  const table = league.table(week, at);
  const records = league.standings(at);
  const spent = (team: number) =>
    league.moves
      .filter((move) => move.at <= at && move.type === "waiver" && move.teams[0] === team)
      .reduce((sum, move) => sum + move.bid, 0);
  const games = period > LAST_WEEK ? [] : league.games(week, at);
  const mine = games.find((game) => game.a === MINE || game.b === MINE);
  const opponent = mine === undefined ? null : mine.a === MINE ? mine.b : mine.a;
  const seats = table[MINE]?.starters ?? [];
  return {
    season: SEASON,
    name: ESPN_NAME,
    keeperCount: 0,
    period,
    teamId: MINE + 1,
    lineupSlotCounts: SLOT_COUNTS,
    faabBudget: 100,
    faabSpent: spent(MINE),
    teams: rosters.map((roster, team) => ({
      id: team + 1,
      name: names[team] ?? "",
      players: numbers(league, roster),
      reserve: [],
      starters: numbers(league, table[team]?.starters ?? []),
      wins: records[team]?.w ?? 0,
      losses: records[team]?.l ?? 0,
      ties: records[team]?.t ?? 0,
      pointsFor: cents(records[team]?.pf ?? 0),
      faabSpent: spent(team),
      waiverRank: team + 1,
      eliminatedInWeek: 0,
    })),
    players: listed(league, rosters, at),
    regularWeeks: PLAYOFF_WEEK - 1,
    playoffTeams: 6,
    matchupWeeks: 1,
    ...(opponent === null ? {} : { opponentTeamId: opponent + 1 }),
    games: games.flatMap(({ a, b }) => (b === null ? [] : [[a + 1, b + 1] as const])),
    finalScoringPeriod: LAST_WEEK,
    firstScoringPeriod: 1,
    scoringType: "H2H_POINTS",
    scoringItems: SCORING,
    leagueType: 0,
    drafted: true,
    tradeDeadline: rollover(nfl, 12),
    lineup: seats.flatMap((id, seat) =>
      id === null
        ? []
        : [
            {
              playerId: espnId(league.player(id)),
              slotId: SLOT_ID[SLOTS[seat] as Slot],
              locked: (nfl.kickoff(league.player(id).team, week) ?? Infinity) <= at,
            },
          ],
    ),
    actuals: true,
  };
}

/** The weeks that are over at `at`. */
const finishedWeeks = (league: League, at: number) =>
  Array.from({ length: Math.min(weekAt(league.nfl, at) - 1, LAST_WEEK) }, (_, i) => i + 1);

function results(league: League, at: number) {
  return finishedWeeks(league, at).flatMap((week) => {
    const table = league.table(week, at);
    return league.games(week, at).flatMap(({ a, b }) =>
      b === null
        ? []
        : [
            {
              week,
              home: a + 1,
              away: b + 1,
              homeScore: table[a]?.points ?? 0,
              awayScore: table[b]?.points ?? 0,
            },
          ],
    );
  });
}

function historyWeek(league: League, week: number, at: number) {
  const until = Math.min(at, rollover(league.nfl, week + 1));
  return {
    week,
    teams: league.table(week, at).map((line, team) => ({
      id: team + 1,
      players: numbers(league, line.players),
      starters: numbers(league, line.starters),
      points: Object.fromEntries(
        line.players.map((id) => [espnId(league.player(id)), league.scored(id, week, until)]),
      ),
    })),
  };
}

function historyMoves(league: League, at: number) {
  return league.moves
    .filter((move) => move.at <= at)
    .map((move) => ({
      kind: move.type,
      week: move.week,
      sides: move.teams.map((team) => ({
        team: team + 1,
        gets: numbers(
          league,
          Object.keys(move.adds).filter((id) => move.adds[id] === team),
        ),
        gives: numbers(
          league,
          Object.keys(move.drops).filter((id) => move.drops[id] === team),
        ),
      })),
    }));
}

function winnersBracket(league: League, at: number) {
  const now = weekAt(league.nfl, at);
  return league.bracket(at).flatMap((round, i) =>
    round.map(([a, b, winner]) => ({
      week: PLAYOFF_WEEK + i,
      home: a + 1,
      ...(b === null ? {} : { away: b + 1 }),
      winner:
        winner === null || now <= PLAYOFF_WEEK + i
          ? ("UNDECIDED" as const)
          : winner === a
            ? ("HOME" as const)
            : ("AWAY" as const),
    })),
  );
}

/** `null` while no week has been played: the extension sends no history then. */
function historyUpload(sleeper: Sleeper, at: number): HistorySnapshot | null {
  const { league } = sleeper;
  const names = teamNames(sleeper);
  const finished = finishedWeeks(league, at);
  if (finished.length === 0) return null;
  const rosters = league.rosters(at);
  const known = new Set([...league.picks, ...rosters.flat()]);
  for (const move of league.moves) for (const id of Object.keys(move.drops)) known.add(id);
  const bracket = winnersBracket(league, at);
  return {
    season: SEASON,
    lineupSlotCounts: SLOT_COUNTS,
    weeks: finished.map((week) => historyWeek(league, week, at)),
    moves: historyMoves(league, at),
    players: [...known].map((id) => ({
      id: espnId(league.player(id)),
      fullName: fullName(league.player(id)),
      defaultPositionId: POSITION_ID[league.player(id).position],
    })),
    games: results(league, at),
    pairings: Array.from({ length: PLAYOFF_WEEK - 1 }, (_, i) => i + 1)
      .filter((week) => week > finished.length)
      .flatMap((week) => league.pairs(week).map(([a, b]) => ({ week, home: a + 1, away: b + 1 }))),
    ...(bracket.length === 0 ? {} : { bracket }),
    playoffReseed: false,
    playoffRoundWeeks: [1, 1, 1],
    regularWeeks: PLAYOFF_WEEK - 1,
    playoffTeams: 6,
    finalScoringPeriod: LAST_WEEK,
    keeperCount: 0,
    teams: teamIds.map((id) => ({ id, name: names[id - 1] ?? "" })),
    leagueName: ESPN_NAME,
    teamId: MINE + 1,
    draft: league.picks.map((id, i) => ({
      pick: i + 1,
      round: Math.floor(i / TEAMS) + 1,
      team: league.teamOfPick(i) + 1,
      player: espnId(league.player(id)),
      keeper: false,
    })),
    draftAuction: false,
  };
}

function rivalriesUpload(league: League, at: number): RivalrySnapshot | null {
  const games = results(league, at).filter((game) => game.week < PLAYOFF_WEEK);
  if (games.length === 0) return null;
  return { teams: teamIds, myTeam: MINE + 1, seasons: [{ season: SEASON, games }], leftOut: 0 };
}

/** The league as ESPN tells it, for the moments before its season (before.ts). */
export function espnRoom(sleeper: Sleeper) {
  return { name: ESPN_NAME, slots: SLOT_COUNTS, scoring: SCORING, teams: teamNames(sleeper) };
}

/** What one read of the league sends, in the order the extension sends it. */
export function espnRead(sleeper: Sleeper, at: number): [route: string, body: object][] {
  const read = [
    ["waivers", waiversUpload(sleeper, at)],
    ["transactions", historyUpload(sleeper, at)],
    ["rivalries", rivalriesUpload(sleeper.league, at)],
  ] as const;
  return read.flatMap(([route, body]) => (body === null ? [] : [[route, body]]));
}
