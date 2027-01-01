/** Sleeper's public answers for the made-up league, and Google's token answer for sign-in.
 * Everything depends on the moment asked about, so a moved clock moves all of it. */
import { createServer, type Server } from "node:http";

import {
  BENCH,
  DRAFT_AT,
  LAST_WEEK,
  League,
  MINE,
  PLAYOFF_WEEK,
  rollover,
  SLOTS,
  TEAMS,
  weekAt,
} from "./league.ts";
import { espnId } from "./espn.ts";
import { points, random, SEASON, WEEKS, type Nfl, type Player, type Stats } from "./nfl.ts";

export const USERNAME = "casey_plays";
export const LEAGUE_ID = "1190000000000002700";
export const LEAGUE_NAME = "Sunday Crew";
export const USER_ID = "770000000000000001";
const NEXT_LEAGUE_ID = "1190000000000007700";
const DRAFT_ID = "1190000000000002800";
const LEAGUE_YEAR_ENDS = Date.UTC(2028, 2, 1);
/** The commissioner renews the league for 2028. */
const RENEWED = Date.UTC(2028, 1, 20, 18);
const HOUR = 3_600_000;
const DAY = 24 * HOUR;

const SCORING = {
  pass_yd: 0.04,
  pass_td: 4,
  pass_int: -1,
  pass_2pt: 2,
  rush_yd: 0.1,
  rush_td: 6,
  rush_2pt: 2,
  rec: 1,
  rec_yd: 0.1,
  rec_td: 6,
  rec_2pt: 2,
  fum_lost: -2,
  fgm_0_19: 3,
  fgm_20_29: 3,
  fgm_30_39: 3,
  fgm_40_49: 4,
  fgm_50p: 5,
  xpm: 1,
  xpmiss: -1,
  fgmiss: -1,
  sack: 1,
  int: 2,
  fum_rec: 2,
  def_td: 6,
  safe: 2,
  blk_kick: 2,
  pts_allow_0: 10,
  pts_allow_1_6: 7,
  pts_allow_7_13: 4,
  pts_allow_14_20: 1,
  pts_allow_21_27: 0,
  pts_allow_28_34: -1,
  pts_allow_35p: -4,
};
const NAMES = "Alex Sam Jo Max Robin Pat Drew Jamie Quinn Lee Avery Ray".split(" ");

/** Draft order: points above the best player likely to be left at his position. */
export function draftRanks(nfl: Nfl): Map<string, number> {
  const spare: Record<string, number> = { QB: 14, RB: 40, WR: 48, TE: 14, K: 12, DEF: 12 };
  const worth = new Map<string, number>();
  for (const position of Object.keys(spare)) {
    const ranked = [...nfl.players.values()]
      .filter((player) => player.position === position)
      .map((player) => [player.id, nfl.seasonProjection(player).pts_ppr ?? 0] as const)
      .sort((a, b) => b[1] - a[1]);
    const replacement = ranked[spare[position] ?? 0]?.[1] ?? 0;
    for (const [id, total] of ranked) worth.set(id, total - replacement);
  }
  const order = [...worth].sort((a, b) => b[1] - a[1]);
  return new Map(order.map(([id], i) => [id, i + 1]));
}

export class Sleeper {
  readonly league: League;
  private readonly ranks: Map<string, number>;

  readonly nfl: Nfl;

  constructor(nfl: Nfl) {
    this.nfl = nfl;
    this.ranks = draftRanks(nfl);
    this.league = new League(nfl, this.ranks);
  }

  private playerJson(player: Player, at: number) {
    const status = this.nfl.injury(player, at);
    const news = this.nfl.newsAt(player, at) ?? at - 4 * DAY;
    return {
      player_id: player.id,
      first_name: player.first,
      last_name: player.last,
      position: player.position,
      fantasy_positions: [player.position],
      team: player.team,
      active: true,
      status: "Active",
      injury_status: status,
      injury_body_part: status === null ? null : "Hamstring",
      news_updated: news,
      years_exp: 1 + (Number.parseInt(player.id, 10) % 9 || 3),
      // ESPN's number for him, by which the server matches an ESPN league's players.
      ...(player.position === "DEF" ? {} : { espn_id: espnId(player) }),
    };
  }

  private row(player: Player, stats: Stats, week: number | null, at: number, season = SEASON) {
    const kickoff = week === null ? null : this.nfl.kickoff(player.team, week);
    return {
      player_id: player.id,
      stats,
      week,
      season: String(season),
      team: player.team,
      player: this.playerJson(player, at),
      date: kickoff === null ? null : new Date(kickoff - 8 * HOUR).toISOString().slice(0, 10),
      updated_at: at,
    };
  }

  private weekRows(kind: "projections" | "stats", week: number, at: number) {
    // From March the weekly files are gone: the server has no reason to read them.
    if (at >= LEAGUE_YEAR_ENDS) return [];
    return [...this.nfl.players.values()].flatMap((player) => {
      const stats =
        kind === "projections"
          ? this.nfl.projection(player, week, at)
          : this.nfl.result(player, week, at);
      return stats === null ? [] : [this.row(player, stats, week, at)];
    });
  }

  private seasonRows(kind: "projections" | "stats", year: number, at: number) {
    if (year !== SEASON && !(kind === "projections" && year === SEASON + 1)) return [];
    return [...this.nfl.players.values()].map((player) => {
      if (kind === "projections") {
        const rank = this.ranks.get(player.id) ?? 999;
        const stats = {
          ...this.nfl.seasonProjection(player),
          adp_ppr: rank,
          adp_half_ppr: rank,
          adp_std: rank,
        };
        return this.row(player, stats, null, at, year);
      }
      const totals: Stats = {};
      for (let week = 1; week <= WEEKS; week++) {
        for (const [key, value] of Object.entries(this.nfl.result(player, week, at) ?? {})) {
          totals[key] = Math.round(((totals[key] ?? 0) + value) * 100) / 100;
        }
      }
      return this.row(player, totals, null, at, year);
    });
  }

  private state(at: number) {
    const base = {
      season: String(SEASON),
      league_season: String(SEASON),
      previous_season: String(SEASON - 1),
      season_start_date: "2027-09-09",
      league_create_season: String(SEASON),
    };
    const preseason = Date.UTC(2027, 7, 5, 4);
    const end = rollover(this.nfl, WEEKS + 1);
    if (at < preseason) return { ...base, season_type: "off", week: 0, leg: 0, display_week: 0 };
    if (at < Date.UTC(2027, 8, 2, 4)) {
      const week = Math.min(4, 1 + Math.floor((at - preseason) / (7 * DAY)));
      return { ...base, season_type: "pre", week, leg: 1, display_week: 1 };
    }
    if (at < end) {
      const week = weekAt(this.nfl, at);
      return { ...base, season_type: "regular", week, leg: week, display_week: week };
    }
    if (at < Date.UTC(2028, 1, 16, 10)) {
      const week = Math.min(4, 1 + Math.floor((at - end) / (7 * DAY)));
      return {
        ...base,
        league_create_season: "2028",
        season_type: "post",
        week,
        leg: 18,
        display_week: 18,
      };
    }
    return {
      season: "2028",
      league_season: "2028",
      previous_season: "2027",
      season_start_date: "2028-09-07",
      league_create_season: "2028",
      season_type: "off",
      week: 0,
      leg: 0,
      display_week: 0,
    };
  }

  private over(at: number): boolean {
    return weekAt(this.nfl, at) > LAST_WEEK;
  }

  private owner(team: number): string {
    return team === MINE ? USER_ID : `7800000000000001${String(team).padStart(2, "0")}`;
  }

  users() {
    return Array.from({ length: TEAMS }, (_, team) => ({
      user_id: this.owner(team),
      display_name: team === MINE ? USERNAME : `${NAMES[team] as string}${team}`,
      is_owner: team === 0,
      metadata:
        team !== MINE && team % 3 !== 0 ? { team_name: `${NAMES[team] as string}'s Team` } : {},
    }));
  }

  private status(at: number): string {
    if (!this.league.drafted()) return "pre_draft";
    if (this.over(at)) return "complete";
    return weekAt(this.nfl, at) >= PLAYOFF_WEEK ? "post_season" : "in_season";
  }

  private leagueJson(at: number) {
    const week = Math.min(weekAt(this.nfl, at), WEEKS);
    const settings: Record<string, number> = {
      num_teams: TEAMS,
      waiver_type: 2,
      waiver_budget: 100,
      waiver_day_of_week: 2,
      waiver_clear_days: 2,
      playoff_week_start: PLAYOFF_WEEK,
      playoff_teams: 6,
      trade_deadline: 11,
      start_week: 1,
      reserve_slots: 1,
      reserve_allow_out: 1,
      leg: week,
    };
    if (week > 1) settings.last_scored_leg = Math.min(week - 1, LAST_WEEK);
    const bracket = this.league.bracket(at);
    const winner = this.over(at) ? bracket.at(-1)?.[0]?.[2] : null;
    return {
      league_id: LEAGUE_ID,
      name: LEAGUE_NAME,
      season: String(SEASON),
      status: this.status(at),
      draft_id: DRAFT_ID,
      previous_league_id: null,
      sport: "nfl",
      season_type: "regular",
      total_rosters: TEAMS,
      roster_positions: [...SLOTS, ...Array<string>(BENCH).fill("BN")],
      scoring_settings: SCORING,
      settings,
      metadata:
        winner === null || winner === undefined
          ? {}
          : { latest_league_winner_roster_id: String(winner + 1) },
    };
  }

  private nextLeague(at: number) {
    const league = this.leagueJson(at);
    const settings: Record<string, number> = { ...league.settings, leg: 1 };
    delete settings.last_scored_leg;
    return {
      ...league,
      league_id: NEXT_LEAGUE_ID,
      season: "2028",
      status: "pre_draft",
      draft_id: `${DRAFT_ID}0`,
      previous_league_id: LEAGUE_ID,
      settings,
      metadata: {},
    };
  }

  private draftJson(at: number) {
    const done = this.league.drafted();
    return {
      draft_id: DRAFT_ID,
      league_id: LEAGUE_ID,
      type: "snake",
      season: String(SEASON),
      sport: "nfl",
      status: done ? "complete" : "pre_draft",
      start_time: DRAFT_AT,
      last_picked: done ? DRAFT_AT + 2 * HOUR : null,
      settings: {
        teams: TEAMS,
        rounds: SLOTS.length + BENCH,
        pick_timer: 60,
        reversal_round: 0,
        slots_qb: 1,
        slots_rb: 2,
        slots_wr: 2,
        slots_te: 1,
        slots_flex: 1,
        slots_k: 1,
        slots_def: 1,
        slots_bn: BENCH,
      },
      metadata: { scoring_type: "ppr", name: LEAGUE_NAME },
      draft_order:
        at > DRAFT_AT - 2 * DAY
          ? Object.fromEntries(
              Array.from({ length: TEAMS }, (_, team) => [this.owner(team), team + 1]),
            )
          : null,
      slot_to_roster_id: Object.fromEntries(
        Array.from({ length: TEAMS }, (_, i) => [String(i + 1), i + 1]),
      ),
    };
  }

  private picks(at: number) {
    return this.league.picks.map((id, i) => {
      const team = this.league.teamOfPick(i);
      const player = this.league.player(id);
      return {
        draft_id: DRAFT_ID,
        pick_no: i + 1,
        round: Math.floor(i / TEAMS) + 1,
        draft_slot: team + 1,
        roster_id: team + 1,
        picked_by: this.owner(team),
        player_id: id,
        metadata: {
          player_id: id,
          first_name: player.first,
          last_name: player.last,
          position: player.position,
          team: player.team,
          status: "Active",
          injury_status: this.nfl.injury(player, at) ?? "",
        },
      };
    });
  }

  private rosters(at: number) {
    const records = this.league.standings(at);
    const drafted = this.league.drafted();
    const week = Math.min(weekAt(this.nfl, at), LAST_WEEK);
    const rosters = drafted ? this.league.rosters(at) : [];
    const table = drafted ? this.league.table(week, at) : [];
    return records.map((record, team) => {
      const used = this.league.moves
        .filter((move) => move.at <= at && move.type === "waiver" && move.teams[0] === team)
        .reduce((sum, move) => sum + move.bid, 0);
      return {
        roster_id: team + 1,
        owner_id: this.owner(team),
        league_id: LEAGUE_ID,
        players: rosters[team] ?? null,
        starters: table[team]?.starters.map((id) => id ?? "0") ?? null,
        reserve: null,
        settings: {
          wins: record.w,
          losses: record.l,
          ties: record.t,
          fpts: Math.floor(record.pf),
          fpts_decimal: Math.round((record.pf % 1) * 100) % 100,
          fpts_against: Math.floor(record.pa),
          fpts_against_decimal: Math.round((record.pa % 1) * 100) % 100,
          waiver_budget_used: used,
          waiver_position: team + 1,
          total_moves: 0,
        },
      };
    });
  }

  private matchups(week: number, at: number) {
    if (!this.league.drafted() || week > LAST_WEEK) return [];
    const now = weekAt(this.nfl, at);
    const table = this.league.table(week <= now ? week : Math.min(now, WEEKS), at);
    const ids = new Map<number, number>();
    this.league.games(week, at).forEach((game, i) => {
      if (game.b === null) return;
      ids.set(game.a, i + 1);
      ids.set(game.b, i + 1);
    });
    const played = week <= now;
    return table.map((line, team) => {
      const score = (id: string) => (played ? this.league.scored(id, week, at) : 0);
      return {
        roster_id: team + 1,
        matchup_id: ids.get(team) ?? null,
        points: played ? line.points : 0,
        starters: line.starters.map((id) => id ?? "0"),
        players: line.players,
        players_points: Object.fromEntries(line.players.map((id) => [id, score(id)])),
        starters_points: line.starters.map((id) => (id === null ? 0 : score(id))),
      };
    });
  }

  private transactions(week: number, at: number) {
    this.league.rosters(at);
    return this.league.moves.flatMap((move, i) => {
      if (move.at > at || move.week !== week) return [];
      const bump = (map: Readonly<Record<string, number>>) =>
        Object.fromEntries(Object.entries(map).map(([id, team]) => [id, team + 1]));
      return [
        {
          transaction_id: String(12000000 + i),
          type: move.type,
          status: "complete",
          leg: week,
          roster_ids: move.teams.map((team) => team + 1),
          adds: bump(move.adds),
          drops: bump(move.drops),
          settings: move.type === "waiver" ? { waiver_bid: move.bid, seq: 0 } : null,
          creator: this.owner(move.teams[0] ?? 0),
          consenter_ids: move.teams.map((team) => team + 1),
          created: move.at - HOUR,
          status_updated: move.at,
          draft_picks: [],
          waiver_budget: [],
        },
      ];
    });
  }

  private winners(at: number) {
    const bracket = this.league.bracket(at);
    if (bracket.length === 0) return [];
    const id = (team: number | null | undefined) =>
      team === null || team === undefined ? null : team + 1;
    const game = (r: number, m: number, round: number, i: number, extra: object = {}) => {
      const [a, b, won] = bracket[round]?.[i] ?? [null, null, null];
      return {
        r,
        m,
        t1: id(a),
        t2: id(b),
        w: id(won),
        l: won === null ? null : id(won === a ? b : a),
        ...extra,
      };
    };
    return [
      game(1, 1, 0, 1),
      game(1, 2, 0, 3),
      game(2, 3, 1, 0),
      game(2, 4, 1, 1),
      game(3, 6, 2, 0, { p: 1 }),
    ];
  }

  private scores(week: number, at: number) {
    return this.nfl.games
      .filter((game) => game.week === week)
      .map((game, i) => {
        const played = Math.min(1, Math.max(0, (at - game.kickoff) / (3.2 * HOUR)));
        return {
          game_id: `${SEASON}${week}${i}`,
          season: String(SEASON),
          week,
          status: played === 1 ? "complete" : played > 0 ? "in_game" : "pre_game",
          metadata: {
            home_team: game.home,
            away_team: game.away,
            date_time: new Date(game.kickoff).toISOString(),
            is_over: played === 1,
            is_in_progress: played > 0 && played < 1,
          },
        };
      });
  }

  /** nflverse's schedule file, as far as it would be filled in at `at`. */
  gamesCsv(at: number): string {
    const header =
      "game_id,season,game_type,week,gameday,weekday,gametime,away_team,away_score,home_team,home_score,result,spread_line,total_line,location,roof,stadium_id,stadium";
    const eastern = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/New_York",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
      weekday: "long",
    });
    const noise = random(5);
    const now = weekAt(this.nfl, at);
    const rows = this.nfl.games.map((game, i) => {
      const part = Object.fromEntries(
        eastern.formatToParts(game.kickoff).map((p) => [p.type, p.value]),
      );
      const over = at >= game.kickoff + 3.3 * HOUR;
      const home = 10 + Math.floor(noise() * 24);
      const away = 10 + Math.floor(noise() * 24);
      const spread = Math.round((noise() - 0.5) * 14 * 2) / 2;
      const total = 38 + Math.floor(noise() * 14);
      const lines = game.week <= now + 1;
      return [
        `${SEASON}_${game.week}_${i}`,
        SEASON,
        "REG",
        game.week,
        `${part.year}-${part.month}-${part.day}`,
        part.weekday,
        `${part.hour}:${part.minute}`,
        game.away,
        over ? away : "",
        game.home,
        over ? home : "",
        over ? home - away : "",
        lines ? spread : "",
        lines ? total : "",
        "Home",
        "outdoors",
        `S${game.home}`,
        `${game.home} Field`,
      ].join(",");
    });
    return `${header}\n${rows.join("\n")}\n`;
  }

  /** What Sleeper answers for `path` at `at`: the body, or `undefined` for no such path. */
  answer(path: string, at: number): unknown {
    this.league.draftIfDue(at);
    const renewed = at >= RENEWED;
    let match: RegExpMatchArray | null;
    if (path === "/v1/state/nfl") return this.state(at);
    if (path === "/v1/players/nfl") {
      return Object.fromEntries(
        [...this.nfl.players.values()].map((p) => [p.id, this.playerJson(p, at)]),
      );
    }
    if (path.startsWith("/v1/players/nfl/trending/")) {
      return [...this.nfl.players.values()]
        .slice(100, 125)
        .map((p, i) => ({ player_id: p.id, count: 60000 - 2000 * i }));
    }
    if ((match = path.match(/^\/v1\/user\/([^/]+)(\/.*)?$/)))
      return this.user(match[1] ?? "", match[2] ?? "", at);
    if ((match = path.match(/^\/v1\/draft\/(\d+)(\/picks|\/traded_picks)?$/))) {
      if (match[1] !== DRAFT_ID) return null;
      if (match[2] === "/picks") return this.picks(at);
      return match[2] === undefined ? this.draftJson(at) : [];
    }
    if ((match = path.match(/^\/v1\/league\/(\d+)(\/.*)?$/)))
      return this.leaguePath(match[1] ?? "", match[2] ?? "", at, renewed);
    if ((match = path.match(/^\/scores\/nfl\/regular\/(\d+)\/(\d+)$/))) {
      const week = Number(match[2]);
      return match[1] === String(SEASON) && week >= 1 && week <= WEEKS ? this.scores(week, at) : [];
    }
    // Nobody plays a playoff game in the made-up season.
    if (/^\/scores\/nfl\/post\/\d+\/\d+$/.test(path)) return [];
    if (path.startsWith("/lines")) return [];
    // Owned and started percent: the better drafted he is, the more leagues have him.
    if (/^\/players\/nfl\/research\/regular\/\d+\/\d+$/.test(path)) {
      return Object.fromEntries(
        [...this.nfl.players.values()].map((p) => {
          const owned = Math.max(0.2, 99 - (this.ranks.get(p.id) ?? 999) / 3);
          return [p.id, { owned, started: owned / 2 }];
        }),
      );
    }
    if ((match = path.match(/^\/(projections|stats)\/nfl\/(\d{4})(?:\/(\d+))?$/))) {
      const kind = match[1] as "projections" | "stats";
      const year = Number(match[2]);
      const week = Number(match[3] ?? 0);
      if (week > 0) return year === SEASON && week <= WEEKS ? this.weekRows(kind, week, at) : [];
      return this.seasonRows(kind, year, at);
    }
    return undefined;
  }

  private user(name: string, rest: string, at: number): unknown {
    if (![USERNAME, USER_ID].includes(name.toLowerCase())) return null;
    if (rest === "") return { username: USERNAME, user_id: USER_ID, display_name: USERNAME };
    const match = rest.match(/^\/(leagues|drafts)\/nfl\/(\d+)$/);
    if (match?.[2] === String(SEASON)) {
      return match[1] === "leagues" ? [this.leagueJson(at)] : [this.draftJson(at)];
    }
    if (match?.[2] === "2028" && at >= RENEWED && match[1] === "leagues")
      return [this.nextLeague(at)];
    return [];
  }

  private leaguePath(id: string, rest: string, at: number, renewed: boolean): unknown {
    if (id === NEXT_LEAGUE_ID && renewed) {
      if (rest === "") return this.nextLeague(at);
      if (rest === "/users") return this.users();
      if (rest === "/rosters") {
        return this.rosters(at).map((roster, i) => ({
          ...roster,
          league_id: id,
          players: null,
          starters: null,
          settings: {
            wins: 0,
            losses: 0,
            ties: 0,
            fpts: 0,
            waiver_budget_used: 0,
            waiver_position: i + 1,
          },
        }));
      }
      return [];
    }
    if (id !== LEAGUE_ID) return null;
    if (rest === "") return this.leagueJson(at);
    if (rest === "/users") return this.users();
    if (rest === "/rosters") return this.rosters(at);
    if (rest === "/drafts") return [this.draftJson(at)];
    if (rest === "/winners_bracket") return this.winners(at);
    if (rest === "/losers_bracket" || rest === "/traded_picks") return [];
    let match: RegExpMatchArray | null;
    if ((match = rest.match(/^\/matchups\/(\d+)$/))) return this.matchups(Number(match[1]), at);
    if ((match = rest.match(/^\/transactions\/(\d+)$/)))
      return this.transactions(Number(match[1]), at);
    return undefined;
  }
}

/** The stand-in web server. `clock` is the season's time in epoch milliseconds; `appOrigin`
 * is where Google's stand-in sends a browser back after "signing in". */
export function serve(
  sleeper: Sleeper,
  clock: () => number,
  missing: (path: string) => void,
): Server {
  return createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://127.0.0.1");
    const send = (
      code: number,
      body: string,
      type = "application/json",
      more: Record<string, string> = {},
    ) => {
      response.writeHead(code, { "content-type": type, ...more });
      response.end(body);
    };
    try {
      if (url.pathname === "/google/auth") {
        const back = new URL(url.searchParams.get("redirect_uri") ?? "");
        back.searchParams.set("state", url.searchParams.get("state") ?? "");
        back.searchParams.set("code", url.searchParams.get("nonce") ?? "");
        send(302, "", "text/plain", { location: back.href });
      } else if (url.pathname === "/google/token") {
        let text = "";
        request.on("data", (chunk: Buffer) => (text += chunk.toString()));
        request.on("end", () => {
          send(
            200,
            JSON.stringify({
              id_token: idToken(new URLSearchParams(text).get("code") ?? "", clock()),
            }),
          );
        });
      } else if (url.pathname === "/games.csv") {
        const at = clock();
        send(200, sleeper.gamesCsv(at), "text/csv", {
          "last-modified": new Date(at).toUTCString(),
        });
      } else {
        const body = sleeper.answer(url.pathname.replace(/\/$/, ""), clock());
        if (body === undefined) missing(url.pathname);
        send(body === undefined ? 404 : 200, JSON.stringify(body ?? null));
      }
    } catch (error) {
      missing(`${url.pathname}: ${String(error)}`);
      send(500, "{}");
    }
  });
}

function idToken(nonce: string, at: number): string {
  const part = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const seconds = Math.floor(at / 1000);
  const claims = {
    iss: "https://accounts.google.com",
    aud: "stand-in",
    exp: seconds + 3000,
    iat: seconds,
    nonce,
    sub: "season-person",
    email: "casey@example.com",
    email_verified: true,
  };
  return [part({ alg: "none" }), part(claims), "x"].join(".");
}

export { points };
