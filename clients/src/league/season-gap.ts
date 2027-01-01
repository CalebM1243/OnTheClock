/** What stood between your team and the champion (issue #3049): points split by how each
 * player came, and the bench. Pure. It says what happened, not who managed well. */
import type { GapTeamOut, InjuryTeamOut, PlayoffOdds, TransactionCard } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { teamLabel } from "./names";

export type PartId = "drafted" | "kept" | "before" | "added" | "traded" | "lineups";

const PARTS: readonly { readonly id: PartId; readonly name: string; readonly best: string }[] = [
  { id: "drafted", name: "Draft", best: "best draft pick" },
  { id: "kept", name: "Keepers", best: "best keeper" },
  { id: "before", name: "Already on the team", best: "best player kept on" },
  { id: "added", name: "Pickups", best: "best pickup" },
  { id: "traded", name: "Trades", best: "best player traded for" },
  { id: "lineups", name: "Lineups", best: "" },
];
/** Shown even at nothing: every league has a draft, pickups, trades and lineups. */
const ALWAYS: readonly PartId[] = ["drafted", "added", "traded", "lineups"];

export interface Part {
  readonly id: PartId;
  readonly name: string;
  /** Whole points, yours less the other's: below nothing, it cost you. */
  readonly points: number;
  /** "9th of 10". */
  readonly stood: string;
  readonly note: string | null;
}

export interface Gap {
  readonly season: number | null;
  /** You won the title, and the other team came second. */
  readonly won: boolean;
  readonly rival: string;
  /** Your starting points less theirs, whole. The parts add up to it. */
  readonly total: number;
  readonly parts: readonly Part[];
  /** Wins the schedule gave you; said when you outscored the champion. */
  readonly luck: number | null;
}

const couldTotal = (t: GapTeamOut): number =>
  Object.values(t.could).reduce<number>((sum, v) => sum + (v ?? 0), 0);
const bench = (t: GapTeamOut): number => couldTotal(t) - t.started;
const value = (t: GapTeamOut, id: PartId): number =>
  id === "lineups" ? -bench(t) : (t.could[id] ?? 0);

/** Whole numbers that add to the whole of their sum: the largest remainders round up. */
export function wholes(exact: readonly number[]): readonly number[] {
  const total = Math.round(exact.reduce((sum, v) => sum + v, 0));
  const out = exact.map(Math.floor);
  const left = total - out.reduce((sum, v) => sum + v, 0);
  const byRest = exact
    .map((v, i) => ({ i, rest: v - Math.floor(v) }))
    .sort((a, b) => b.rest - a.rest);
  for (const { i } of byRest.slice(0, left)) out[i] = (out[i] ?? 0) + 1;
  return out;
}

/** The team it is told against: the champion, or second place when you are the champion. */
export function rivalOf(odds: PlayoffOdds, mine: number, champion: number): number | null {
  if (mine !== champion) return champion;
  return odds.bracket?.teams.find((t) => t.outRound === "final")?.team ?? null;
}

function benchNote(card: TransactionCard, mine: number): string | null {
  const weeks = card.regret?.teams.find((t) => t.team === mine)?.weeks ?? [];
  const worst = [...weeks].sort((a, b) => b.regret - a.regret)[0];
  if (worst === undefined || worst.regret <= 0) return null;
  return `Week ${worst.week} left ${Math.round(worst.regret)} points on your bench.`;
}

/** An injured player is named before anything is called a draft gap. */
function hurtNote(injured: InjuryTeamOut | null): string {
  const worst = [...(injured?.players ?? [])].sort((a, b) => b.points - a.points)[0];
  if (worst === undefined || worst.weeks.length === 0) return "";
  const n = worst.weeks.length;
  return ` ${worst.name} missed ${n} ${n === 1 ? "week" : "weeks"} hurt.`;
}

interface Sides {
  readonly mine: GapTeamOut;
  readonly rival: GapTeamOut;
  readonly name: string;
}

function noteOf(
  sides: Sides,
  part: (typeof PARTS)[number],
  points: number,
  card: TransactionCard,
  injured: InjuryTeamOut | null,
): string | null {
  if (part.id === "lineups") return benchNote(card, sides.mine.team);
  const behind = points < 0;
  const found = (behind ? sides.rival : sides.mine).best[part.id];
  if (found === undefined) return null;
  const whose = behind ? `${sides.name}'s` : "Your";
  const said = `${whose} ${part.best}, ${found.name}, gave ${Math.round(found.points)} points.`;
  return part.id === "drafted" && behind ? said + hurtNote(injured) : said;
}

function stood(all: readonly GapTeamOut[], mine: GapTeamOut, id: PartId): string {
  const place = 1 + all.filter((t) => value(t, id) > value(mine, id)).length;
  return `${ordinal(place)} of ${all.length}`;
}

function partsOf(sides: Sides, card: TransactionCard, injured: InjuryTeamOut | null): Part[] {
  const used = PARTS.filter(
    (p) => ALWAYS.includes(p.id) || value(sides.mine, p.id) !== 0 || value(sides.rival, p.id) !== 0,
  );
  const points = wholes(used.map((p) => value(sides.mine, p.id) - value(sides.rival, p.id)));
  return used.map((p, i) => ({
    id: p.id,
    name: p.name,
    points: points[i] ?? 0,
    stood: stood(card.gap ?? [], sides.mine, p.id),
    note: noteOf(sides, p, points[i] ?? 0, card, injured),
  }));
}

/** Your team and the one it is told against; `null` when either can't be told. */
function sidesOf(odds: PlayoffOdds, card: TransactionCard, champion: number): Sides | null {
  const team = odds.mine ?? card.mine;
  if (team === undefined || team === null || card.regret?.bestBall === true) return null;
  const rivalId = rivalOf(odds, team, champion);
  const mine = card.gap?.find((t) => t.team === team);
  const rival = card.gap?.find((t) => t.team === rivalId);
  if (mine === undefined || rival === undefined) return null;
  return { mine, rival, name: teamLabel(odds.teamNames, rival.team) };
}

/** `null` until there is a champion, and where the parts can't be told (no draft). */
export function gapOf(
  odds: PlayoffOdds | null,
  card: TransactionCard | null,
  champion: number | null,
  injured: InjuryTeamOut | null = null,
): Gap | null {
  if (odds === null || card === null || champion === null) return null;
  const sides = sidesOf(odds, card, champion);
  if (sides === null) return null;
  const { mine, name } = sides;
  const team = mine.team;
  const parts = partsOf(sides, card, injured);
  return {
    season: card.season ?? null,
    won: team === champion,
    rival: name,
    total: parts.reduce((sum, p) => sum + p.points, 0),
    parts,
    luck: card.luck?.teams.find((t) => t.team === team)?.luck ?? null,
  };
}

/** You won the title: "What won it" only where you outscored second place. */
function wonWords(gap: Gap, by: number, points: string): string {
  if (gap.total > 0) return `What won it: ${points} ahead of ${gap.rival}`;
  if (gap.total === 0) return `You won the title while scoring as many points as ${gap.rival}`;
  const fewer = by === 1 ? "point" : "points";
  return `You won the title while scoring ${by} fewer ${fewer} than ${gap.rival}`;
}

/** What the card says first. */
export function gapHeadline(gap: Gap): string {
  const by = Math.abs(gap.total);
  const points = `${by} ${by === 1 ? "point" : "points"}`;
  if (gap.won) return wonWords(gap, by, points);
  if (gap.total > 0) return `You scored ${points} more than ${gap.rival}, the champion`;
  if (gap.total === 0) return `You scored as much as ${gap.rival}, the champion`;
  return `${gap.rival}, the champion, scored ${points} more than you`;
}

export function luckLine(gap: Gap): string | null {
  if (gap.won || gap.total <= 0 || gap.luck === null) return null;
  if (Math.abs(gap.luck) < 0.05) return "You got the wins your scores earned.";
  const wins = Math.abs(gap.luck).toFixed(1);
  return `The schedule ${gap.luck > 0 ? "gave you" : "cost you"} ${wins} wins.`;
}
