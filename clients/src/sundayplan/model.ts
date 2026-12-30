/**
 * "Your Sunday" (issue #2225): the week's games by kickoff, each with your starters and
 * your opponents' starters in every league. The games that matter most stand first, by a
 * sum anyone can check: the expected points of every starter in the game, yours and
 * theirs, once for each league he starts in. No browser globals here.
 */
import { owned } from "../league/swap-words";
import type { LineupOut, LineupPlayerOut, MatchupOut, NflGameOut } from "../core/api.gen";
import { leagueKey, type MyLeague } from "../league/all-leagues";
import { byMan, type Seen, type Who } from "../league/same-man";
import { resultText } from "../league/matchup-words";

/** What one league adds. */
export interface Week {
  readonly league: MyLeague;
  /** Your starters. */
  readonly starts: readonly LineupPlayerOut[];
  /** The starters against you; none without an opponent. */
  readonly against: readonly LineupPlayerOut[];
  /** Starting spots with nobody in them, where the site says who you start. */
  readonly empty: readonly string[];
  /** "You won by 5.8.", once nobody on either side is left to play. */
  readonly result?: string | null;
}

const found = (players: readonly (LineupPlayerOut | null)[]): LineupPlayerOut[] =>
  players.filter((player): player is LineupPlayerOut => player !== null);

export function weekOf(league: MyLeague, lineup: LineupOut, both: MatchupOut | null): Week {
  const set = lineup.startersKnown ? (lineup.setSeats ?? null) : null;
  const empty = (set ?? []).filter((seat) => seat.player === null).map((seat) => seat.slot);
  if (both !== null) {
    return {
      league,
      starts: found(both.seats.map((seat) => seat.mine)),
      against: found(both.seats.map((seat) => seat.theirs)),
      empty,
      result: resultText(lineup),
    };
  }
  const starts = found((set ?? lineup.best).map((s) => s.player));
  return { league, starts, against: [], empty, result: resultText(lineup) };
}

/** The statuses that mean he won't play. */
const RULED_OUT = new Set(["out", "ir", "pup", "sus", "suspended", "na", "dnr", "cov"]);
export const ruledOut = (injury: string | null): boolean =>
  injury !== null && RULED_OUT.has(injury.toLowerCase().replaceAll(/[^a-z]/g, ""));

export interface ToDo {
  readonly league: MyLeague;
  readonly what: string;
}

const kicked = (game: NflGameOut | undefined, now: number): boolean =>
  game !== undefined &&
  (game.state === "on" || game.state === "over" || Date.parse(game.kickoff ?? "") <= now);

const clubGame = (games: readonly NflGameOut[], team: string | null): NflGameOut | undefined =>
  games.find((game) => game.away === team || game.home === team);

/** Why a starter of yours should come out, `null` when nothing says so or it is too late.
 * `open`: a game is still to start, so somebody could take a bye's place. */
function fault(
  player: LineupPlayerOut,
  games: readonly NflGameOut[],
  now: number,
  open: boolean,
): string | null {
  const game = clubGame(games, player.team);
  if (kicked(game, now)) return null;
  if (player.team !== null && game === undefined) return open ? `${player.name} is on a bye` : null;
  if (game?.state === "postponed" || game?.state === "canceled") {
    return `${owned(player.name)} game is ${game.state}`;
  }
  return ruledOut(player.injury) ? `${player.name} is ruled out` : null;
}

/** What to change before it locks: empty spots and starters who won't play. */
export function todos(
  weeks: readonly Week[],
  games: readonly NflGameOut[],
  now: number,
): readonly ToDo[] {
  const open = !(games.length > 0 && games.every((game) => kicked(game, now)));
  return weeks.flatMap(({ league, starts, empty }) => [
    ...(!open ? [] : empty.map((slot) => ({ league, what: `Your ${slot} spot is empty` }))),
    ...starts.flatMap((player) => {
      const what = fault(player, games, now, open);
      return what === null ? [] : [{ league, what }];
    }),
  ]);
}

export type Side = "for" | "against" | "both";

export interface Man {
  readonly key: string;
  readonly player: LineupPlayerOut;
  /** The league his id is from, where his view asks about him. */
  readonly league: MyLeague;
  readonly side: Side;
  readonly mine: readonly MyLeague[];
  readonly theirs: readonly MyLeague[];
  /** Expected points, added over every league he starts in, for or against you. */
  readonly expected: number;
  /** Scored so far, lowest and highest over the leagues; `null` when none says. */
  readonly scored: readonly [number, number] | null;
}

interface Sighting extends Seen {
  readonly part: "starts" | "against";
  readonly player: Who & { readonly full: LineupPlayerOut };
}

const sighting =
  (league: MyLeague, part: Sighting["part"]) =>
  (full: LineupPlayerOut): Sighting => ({
    part,
    league,
    player: {
      playerId: full.playerId,
      name: full.name,
      position: full.position,
      team: full.team,
      injury: full.injury,
      full,
    },
  });

const unique = (seen: readonly Sighting[]): MyLeague[] => [
  ...new Map(seen.map((one) => [leagueKey(one.league), one.league])).values(),
];

function manOf(key: string, seen: readonly Sighting[]): Man | null {
  const [first] = seen;
  if (first === undefined) return null;
  const mine = unique(seen.filter((one) => one.part === "starts"));
  const theirs = unique(seen.filter((one) => one.part === "against"));
  const scored = seen.flatMap((one) => one.player.full.scored ?? []);
  const side = mine.length === 0 ? "against" : theirs.length === 0 ? "for" : "both";
  return {
    key,
    player: first.player.full,
    league: first.league,
    side,
    mine,
    theirs,
    expected: seen.reduce(
      (sum, one) => sum + (one.player.full.counted ?? one.player.full.projected ?? 0),
      0,
    ),
    scored: scored.length === 0 ? null : [Math.min(...scored), Math.max(...scored)],
  };
}

/** Every starter in your leagues, once, the most expected points first. */
export function men(weeks: readonly Week[]): readonly Man[] {
  const all = weeks.flatMap((week) => [
    ...week.starts.map(sighting(week.league, "starts")),
    ...week.against.map(sighting(week.league, "against")),
  ]);
  return [...byMan(all)]
    .flatMap(([key, seen]) => manOf(key, seen) ?? [])
    .sort((a, b) => b.expected - a.expected || a.player.name.localeCompare(b.player.name));
}

export interface GameRow {
  readonly game: NflGameOut;
  readonly men: readonly Man[];
  /** The sum that puts it in order. */
  readonly expected: number;
}

/** The games with a starter of yours or against you, in the order given. */
export function gameRows(games: readonly NflGameOut[], all: readonly Man[]): readonly GameRow[] {
  return games.flatMap((game) => {
    const here = all.filter((man) => clubGame([game], man.player.team) !== undefined);
    const expected = here.reduce((sum, man) => sum + man.expected, 0);
    return here.length === 0 ? [] : [{ game, men: here, expected }];
  });
}

/** Where a game stands for the page's order: a canceled one is done with. */
export type Phase = "on" | "coming" | "over";

export const phaseOf = ({ state }: NflGameOut): Phase =>
  state === "on" ? "on" : state === "over" || state === "canceled" ? "over" : "coming";

export interface Slot {
  /** "Sunday 12:00 PM", in the reader's own time zone. */
  readonly head: string;
  readonly rows: readonly GameRow[];
}

const when = (row: GameRow): number => Date.parse(row.game.kickoff ?? "") || Infinity;

/** By kickoff time, Thursday first; within one time, as `rank` lists the home clubs, so
 * that a row already on screen keeps its place. */
export function slots(
  rows: readonly GameRow[],
  head: (kickoff: string | null) => string,
  rank: readonly string[],
): readonly Slot[] {
  const place = (row: GameRow): number => rank.indexOf(row.game.home);
  const order = [...rows].sort((a, b) => when(a) - when(b) || place(a) - place(b));
  const found = new Map<string, GameRow[]>();
  for (const row of order) {
    const key = head(row.game.kickoff);
    found.set(key, [...(found.get(key) ?? []), row]);
  }
  return [...found].map(([title, list]) => ({ head: title, rows: list }));
}

/** The home clubs, the games that matter most first. */
export const byWeight = (rows: readonly GameRow[]): readonly string[] =>
  [...rows].sort((a, b) => b.expected - a.expected).map((row) => row.game.home);

/** More than this before the week's first kickoff, lineups say little. */
const EARLY_MS = 44 * 3_600_000;

export function early(games: readonly NflGameOut[], now: number): boolean {
  const times = games.map((game) => Date.parse(game.kickoff ?? "")).filter(Number.isFinite);
  return times.length > 0 && Math.min(...times) - now > EARLY_MS;
}
