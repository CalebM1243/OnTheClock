/**
 * The preseason page's numbers (issue #2710): the weeks and their dates, one row a player,
 * and who led each club. Counts only: nothing here ranks a player for a draft.
 */
import type { PreseasonLineOut, PreseasonSatOut } from "../core/api.gen";

export const POSITIONS = ["QB", "RB", "WR", "TE"] as const;

/** A position's heading, said the way the ages page says it. */
export const MANY: Readonly<Record<string, string>> = {
  QB: "Quarterbacks",
  RB: "Running backs",
  WR: "Wide receivers",
  TE: "Tight ends",
};

/** A week's number, or every game. */
export type Chosen = number | "all";

const MONTHS = [
  ...["January", "February", "March", "April", "May", "June"],
  ...["July", "August", "September", "October", "November", "December"],
];

const parts = (day: string): [number, number] => [
  Number(day.slice(8, 10)),
  Number(day.slice(5, 7)) - 1,
];

/** "13-15 August", "31 July-2 August", "6 August". */
export function datesWords(days: readonly string[]): string {
  const sorted = [...days].sort();
  const first = sorted[0];
  const last = sorted[sorted.length - 1];
  if (first === undefined || last === undefined) return "";
  const [from, fromMonth] = parts(first);
  const [to, toMonth] = parts(last);
  const end = `${to} ${MONTHS[toMonth] ?? ""}`;
  if (first === last) return end;
  return fromMonth === toMonth ? `${from}-${end}` : `${from} ${MONTHS[fromMonth] ?? ""}-${end}`;
}

export interface Tab {
  readonly week: number;
  readonly label: string;
}

/** A tab a week that was played. Sites number these weeks differently, so the dates lead. */
export function tabs(lines: readonly PreseasonLineOut[]): readonly Tab[] {
  const weeks = [...new Set(lines.map((line) => line.week))].sort((a, b) => a - b);
  return weeks.map((week) => {
    const dates = datesWords(lines.filter((line) => line.week === week).map((line) => line.day));
    return { week, label: week === 0 ? `Hall of Fame game, ${dates}` : dates };
  });
}

/** One player, over one game or over all of his. */
export interface Row {
  readonly playerId: string;
  readonly name: string;
  readonly position: string;
  /** His club in the latest of these games. */
  readonly team: string;
  readonly games: number;
  readonly started: number;
  /** `null`: a game of his has no count. */
  readonly snaps: number | null;
  readonly teamSnaps: number | null;
  readonly targets: number;
  readonly carries: number;
}

const added = (a: number | null, b: number | null | undefined): number | null =>
  a === null || b === null || b === undefined ? null : a + b;

function together(row: Row, line: PreseasonLineOut): Row {
  return {
    ...row,
    team: line.team,
    games: row.games + 1,
    started: row.started + (line.started ? 1 : 0),
    snaps: added(row.snaps, line.snaps),
    teamSnaps: added(row.teamSnaps, line.teamSnaps),
    targets: row.targets + line.targets,
    carries: row.carries + line.carries,
  };
}

/** His share of the team's snaps; `null` when either count is missing. */
export const share = (row: Row): number | null =>
  row.snaps === null || row.teamSnaps === null ? null : row.snaps / row.teamSnaps;

const order = (a: Row, b: Row): number =>
  (share(b) ?? -1) - (share(a) ?? -1) || (b.snaps ?? -1) - (a.snaps ?? -1);

/** The rows of a week, or of every game, the largest share of snaps first. */
export function rows(lines: readonly PreseasonLineOut[], pick: Chosen): readonly Row[] {
  const found = new Map<string, Row>();
  const chosen = lines.filter((line) => pick === "all" || line.week === pick);
  for (const line of [...chosen].sort((a, b) => a.week - b.week)) {
    const zero = { games: 0, started: 0, snaps: 0, teamSnaps: 0, targets: 0, carries: 0 };
    const { playerId, name, position, team } = line;
    const row = found.get(playerId) ?? { playerId, name, position, team, ...zero };
    found.set(playerId, together(row, line));
  }
  return [...found.values()].sort(order);
}

/** "18 of 64 snaps"; the count alone without the team's; never 0 for a missing one. */
export function snapsWords(row: Row): string {
  if (row.snaps === null) return "snaps unknown";
  if (row.teamSnaps === null) return `${row.snaps} ${row.snaps === 1 ? "snap" : "snaps"}`;
  return `${row.snaps} of ${row.teamSnaps} snaps`;
}

export function startedWords(row: Row): string {
  if (row.started === 0) return "";
  return row.games === 1 ? "Started" : `Started ${row.started} of ${row.games}`;
}

const count = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`;

export const targetsWords = (n: number): string => count(n, "target", "targets");
export const carriesWords = (n: number): string => count(n, "carry", "carries");

/** Who started at quarterback, back and receiver: the one with most snaps of those who did. */
export function starters(club: readonly Row[]): string {
  return (["QB", "RB", "WR"] as const)
    .flatMap((position) => {
      const one = club.find((row) => row.position === position && row.started > 0);
      return one === undefined ? [] : [`${position} ${one.name}`];
    })
    .join(" · ");
}

/** The sat-out men of a week, or of every game with how many each sat. */
export function satOut(
  list: readonly PreseasonSatOut[],
  pick: Chosen,
): readonly (PreseasonSatOut & { readonly games: number })[] {
  const found = new Map<string, PreseasonSatOut & { games: number }>();
  for (const one of list) {
    if (pick !== "all" && one.week !== pick) continue;
    const before = found.get(one.playerId);
    found.set(one.playerId, { ...one, games: (before?.games ?? 0) + 1 });
  }
  return [...found.values()].sort((a, b) => a.team.localeCompare(b.team));
}
