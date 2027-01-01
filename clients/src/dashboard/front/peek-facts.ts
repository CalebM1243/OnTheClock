/**
 * "See your league": the facts drawn from what Sleeper said (peek-read.ts). Every number is
 * arithmetic on the league's own scores and standings: place, record, the record against
 * every team each week, points left on the bench by Sleeper's own count. Nothing here is
 * Handcuff's advice or a forecast, so nothing here needs a row in docs/CLAIMS.md.
 */
import type { PeekEntry, PeekLeagueData, PeekManager, PeekRoster, PeekState } from "./peek-read";

export interface WeekFact {
  readonly week: number;
  readonly points: number;
  /** The team played that week; null in a week without an opponent. */
  readonly against: number | null;
  readonly result: "won" | "lost" | "tied" | null;
  /** The league's best score that week was this team's. */
  readonly top: boolean;
}

export interface TeamFace {
  readonly name: string;
  readonly avatar: string | null;
}

export interface NowFact {
  readonly week: number;
  readonly playoffs: boolean;
  readonly mine: number;
  readonly theirs: number;
  readonly opponent: TeamFace;
  /** Nobody has a point yet. */
  readonly waiting: boolean;
  /** The visitor's starters: Sleeper's player id (a club's letters for a defense), the
   * lineup spot and the points so far. */
  readonly starters: readonly {
    readonly id: string;
    readonly spot: string;
    readonly points: number;
  }[];
}

export interface AllPlay {
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
  /** 1 is the league's best record against everyone. */
  readonly rank: number;
  /** Head-to-head wins in those same weeks, less the wins that scoring alone would
   * expect: above zero the schedule helped, below zero it hurt. */
  readonly luck: number;
}

/** One team in the league's table of schedule luck. */
export interface LuckRow {
  readonly rosterId: number;
  /** Whose team it is, to show the card for them; null for a team without a manager. */
  readonly userId: string | null;
  readonly team: TeamFace;
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
  /** As AllPlay.luck. */
  readonly luck: number;
  readonly mine: boolean;
}

export interface SeasonFacts {
  readonly me: TeamFace;
  readonly teams: number;
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
  /** 1 is first: by wins, then by points, as Sleeper orders its standings. */
  readonly place: number;
  readonly points: number;
  readonly pointsRank: number;
  /** Null when there are too few finished weeks to say anything. */
  readonly allPlay: AllPlay | null;
  /** Null in best ball, or where Sleeper doesn't count it. */
  readonly bench: { readonly left: number; readonly leagueAverage: number } | null;
  readonly weeks: readonly WeekFact[];
  readonly best: WeekFact | null;
  readonly topScores: number;
  readonly now: NowFact | null;
  readonly champion: boolean;
  /** A guillotine league: whether this team is still in. Null in any other league. */
  readonly chopped: { readonly outWeek: number | null; readonly left: number } | null;
  /** Every team's schedule luck, the luckiest first; empty when it is too early to say. */
  readonly table: readonly LuckRow[];
}

export const teamName = (manager: PeekManager | undefined): string =>
  manager === undefined ? "A team" : (manager.teamName ?? manager.name);

const faceOf = (roster: PeekRoster | undefined, managers: readonly PeekManager[]): TeamFace => {
  const manager = managers.find((one) => one.userId === roster?.ownerId);
  return { name: teamName(manager), avatar: manager?.avatar ?? null };
};

/** The visitor's roster: theirs, or one they share. */
export function rosterOfUser(rosters: readonly PeekRoster[], userId: string): PeekRoster | null {
  return (
    rosters.find((roster) => roster.ownerId === userId) ??
    rosters.find((roster) => roster.coOwners.includes(userId)) ??
    null
  );
}

const winShare = (roster: PeekRoster): number => roster.wins + roster.ties / 2;

/** 1 + how many are strictly ahead. */
function rankBy<T>(all: readonly T[], one: T, ahead: (a: T, b: T) => boolean): number {
  return 1 + all.filter((other) => other !== one && ahead(other, one)).length;
}

/** The regular-season weeks whose scores are final, oldest first. */
export function finishedWeeks(data: PeekLeagueData, state: PeekState): readonly number[] {
  const { league } = data;
  const lastRegular = league.playoffStart > 1 ? league.playoffStart - 1 : 18;
  const running = league.season === state.season && league.status === "in_season";
  // A week being played has scores that still move: it is finished once Sleeper says it
  // scored it, or once the calendar is past it.
  const done = running ? Math.max(league.lastScored, state.week - 1) : 18;
  return [...data.weeks.keys()]
    .filter((week) => week <= Math.min(lastRegular, done))
    .filter((week) => (data.weeks.get(week) ?? []).some((entry) => entry.points > 0))
    .sort((a, b) => a - b);
}

const playing = (entries: readonly PeekEntry[]): readonly PeekEntry[] =>
  entries.filter((entry) => entry.matchupId !== null);

function weekFact(week: number, entries: readonly PeekEntry[], mine: number): WeekFact | null {
  const me = entries.find((entry) => entry.rosterId === mine);
  if (me === undefined) return null;
  const field = playing(entries);
  const scores = (field.length > 0 ? field : entries).map((entry) => entry.points);
  const other =
    me.matchupId === null
      ? undefined
      : entries.find((entry) => entry.matchupId === me.matchupId && entry.rosterId !== mine);
  const result =
    other === undefined
      ? null
      : me.points > other.points
        ? "won"
        : me.points < other.points
          ? "lost"
          : "tied";
  return {
    week,
    points: me.points,
    against: other?.points ?? null,
    result,
    top: me.points > 0 && me.points >= Math.max(...scores),
  };
}

/** Each roster's record against every other team that played, over the given weeks. */
export function allPlayRecords(
  data: PeekLeagueData,
  weeks: readonly number[],
): ReadonlyMap<number, { wins: number; losses: number; ties: number }> {
  const records = new Map<number, { wins: number; losses: number; ties: number }>();
  for (const week of weeks) {
    const field = playing(data.weeks.get(week) ?? []);
    for (const entry of field) {
      const record = records.get(entry.rosterId) ?? { wins: 0, losses: 0, ties: 0 };
      for (const other of field) {
        if (other === entry) continue;
        if (entry.points > other.points) record.wins += 1;
        else if (entry.points < other.points) record.losses += 1;
        else record.ties += 1;
      }
      records.set(entry.rosterId, record);
    }
  }
  return records;
}

const share = (record: { wins: number; losses: number; ties: number }): number => {
  const games = record.wins + record.losses + record.ties;
  return games === 0 ? 0 : (record.wins + record.ties / 2) / games;
};

/** Fewer finished weeks than this say nothing about a schedule. */
export const MIN_WEEKS_FOR_LUCK = 4;

function allPlayOf(data: PeekLeagueData, weeks: readonly WeekFact[], mine: number): AllPlay | null {
  const played = weeks.filter((week) => week.result !== null);
  if (played.length < MIN_WEEKS_FOR_LUCK) return null;
  const records = allPlayRecords(
    data,
    played.map((week) => week.week),
  );
  const record = records.get(mine);
  if (record === undefined) return null;
  const won = played.reduce(
    (sum, week) => sum + (week.result === "won" ? 1 : week.result === "tied" ? 0.5 : 0),
    0,
  );
  return {
    ...record,
    rank: rankBy([...records.values()], record, (a, b) => share(a) > share(b) + 1e-9),
    luck: won - share(record) * played.length,
  };
}

function nowOf(data: PeekLeagueData, state: PeekState, mine: number): NowFact | null {
  const { league } = data;
  if (league.season !== state.season) return null;
  if (league.status !== "in_season" && league.status !== "post_season") return null;
  const entries = data.weeks.get(state.week) ?? [];
  const me = entries.find((entry) => entry.rosterId === mine);
  if (me === undefined || me.matchupId === null) return null;
  const other = entries.find(
    (entry) => entry.matchupId === me.matchupId && entry.rosterId !== mine,
  );
  if (other === undefined) return null;
  return {
    week: state.week,
    playoffs: league.playoffStart > 0 && state.week >= league.playoffStart,
    mine: me.points,
    theirs: other.points,
    opponent: faceOf(
      data.rosters.find((roster) => roster.rosterId === other.rosterId),
      data.managers,
    ),
    waiting: me.points === 0 && other.points === 0,
    starters: me.starters
      .map((id, at) => ({
        id,
        spot: league.spots[at] ?? "",
        points: me.starterPoints[at] ?? 0,
      }))
      .filter((starter) => starter.id !== "0"),
  };
}

function benchOf(data: PeekLeagueData, mine: PeekRoster): SeasonFacts["bench"] {
  if (data.league.bestBall || mine.possible === null) return null;
  const left = (roster: PeekRoster): number | null =>
    roster.possible === null || roster.possible < roster.points
      ? null
      : roster.possible - roster.points;
  const own = left(mine);
  const all = data.rosters.map(left).filter((value): value is number => value !== null);
  // All zero: the league doesn't count it (or nothing has been played).
  if (own === null || all.every((value) => value === 0)) return null;
  return { left: own, leagueAverage: all.reduce((sum, value) => sum + value, 0) / all.length };
}

/** A roster's finished weeks, oldest first. */
function weeksOf(data: PeekLeagueData, finished: readonly number[], rosterId: number): WeekFact[] {
  return finished
    .map((week) => weekFact(week, data.weeks.get(week) ?? [], rosterId))
    .filter((fact): fact is WeekFact => fact !== null);
}

/** Every team's schedule luck, the luckiest first: the same sum as the visitor's own. */
function luckTable(
  data: PeekLeagueData,
  finished: readonly number[],
  mine: number,
): readonly LuckRow[] {
  const rows: LuckRow[] = [];
  for (const roster of data.rosters) {
    const allPlay = allPlayOf(data, weeksOf(data, finished, roster.rosterId), roster.rosterId);
    if (allPlay === null) continue;
    rows.push({
      rosterId: roster.rosterId,
      userId: roster.ownerId,
      team: faceOf(roster, data.managers),
      wins: roster.wins,
      losses: roster.losses,
      ties: roster.ties,
      luck: allPlay.luck,
      mine: roster.rosterId === mine,
    });
  }
  // A table of one or two teams is no table.
  return rows.length < 3 ? [] : rows.sort((a, b) => b.luck - a.luck || a.rosterId - b.rosterId);
}

/** What to say of one league for this visitor; null when they have no team in it. */
export function seasonFacts(
  data: PeekLeagueData,
  state: PeekState,
  userId: string,
): SeasonFacts | null {
  const mine = rosterOfUser(data.rosters, userId);
  if (mine === null) return null;
  const finished = finishedWeeks(data, state);
  const weeks = weeksOf(data, finished, mine.rosterId);
  const best = weeks.reduce<WeekFact | null>(
    (top, week) => (top === null || week.points > top.points ? week : top),
    null,
  );
  return {
    me: faceOf(mine, data.managers),
    teams: data.rosters.length,
    wins: mine.wins,
    losses: mine.losses,
    ties: mine.ties,
    place: rankBy(
      data.rosters,
      mine,
      (a, b) => winShare(a) > winShare(b) || (winShare(a) === winShare(b) && a.points > b.points),
    ),
    points: mine.points,
    pointsRank: rankBy(data.rosters, mine, (a, b) => a.points > b.points),
    allPlay: allPlayOf(data, weeks, mine.rosterId),
    bench: benchOf(data, mine),
    weeks,
    best: best !== null && best.points > 0 ? best : null,
    topScores: weeks.filter((week) => week.top).length,
    now: nowOf(data, state, mine.rosterId),
    champion: data.league.winnerRoster === mine.rosterId,
    chopped: data.league.chopped
      ? { outWeek: mine.out, left: data.rosters.filter((one) => one.out === null).length }
      : null,
    table: luckTable(data, finished, mine.rosterId),
  };
}
