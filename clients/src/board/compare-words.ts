/**
 * The Board's comparison (issue #2065), decided from the rows the Board already has: the
 * rank at a position, which number of a row is better and the sentences above. It repeats
 * what the Board says and gives no verdict of its own. No browser globals here.
 */
import type { BoardPlayer } from "../core/api.gen";
import type { Pick } from "../core/pick-order";
import { pickName, usualPick } from "./draft-order";
import { positionRank } from "./model";

/** Who he is first compared with: the next one down at his position, else the next one up. */
export function besideHim(
  player: BoardPlayer,
  players: readonly BoardPlayer[],
): BoardPlayer | undefined {
  const others = players.filter((p) => p.playerId !== player.playerId);
  const same = others
    .filter((p) => p.position === player.position)
    .sort((a, b) => a.valueRank - b.valueRank);
  return same.find((p) => p.valueRank > player.valueRank) ?? same[same.length - 1] ?? others[0];
}

/** Which of a row's numbers is the best one: -1 when none stands out (a tie for it, or
 * fewer than two numbers). */
export function bestOf(values: readonly (number | null)[], lower = false): number {
  const known = values.filter((v): v is number => v !== null);
  if (known.length < 2) return -1;
  const best = lower ? Math.min(...known) : Math.max(...known);
  return known.filter((v) => v === best).length === 1 ? values.indexOf(best) : -1;
}

const SUFFIX = /^(jr\.?|sr\.?|ii|iii|iv|v)$/i;

const surname = (p: BoardPlayer): string => {
  if (p.position === "DEF") return p.name;
  const words = p.name.split(" ").filter((word) => !SUFFIX.test(word));
  return words.slice(1).join(" ") || p.name;
};

/** Surnames, and whole names where two share one. */
function namer(chosen: readonly BoardPlayer[]): (p: BoardPlayer) => string {
  const shared = new Set(chosen.map(surname)).size < chosen.length;
  return shared ? (p) => p.name : surname;
}

export interface CompareAbout {
  /** The whole list, for ranks at a position. */
  readonly players: readonly BoardPlayer[];
  /** The person's picks; empty without a draft spot, in an auction and before a rookie draft. */
  readonly picks: readonly Pick[];
  /** A player's likely price in an auction; `null` outside one. */
  readonly price: ((p: BoardPlayer) => number | null) | null;
  /** Kept by his team, so no pick or price is said of him. */
  readonly kept: (p: BoardPlayer) => boolean;
}

function rankWords(chosen: readonly BoardPlayer[], about: CompareAbout): string {
  const name = namer(chosen);
  const [first, second] = [...chosen].sort((a, b) => a.valueRank - b.valueRank);
  if (first === undefined || second === undefined) return "";
  if (first.valueRank === second.valueRank) return "We rank them the same.";
  if (chosen.length > 2) return `We rank ${name(first)} highest of the three.`;
  const oneSpot = first.position === second.position;
  const places = oneSpot
    ? positionRank(second, about.players) - positionRank(first, about.players)
    : second.valueRank - first.valueRank;
  const unit = places === 1 ? "place" : "places";
  return `We rank ${name(first)} ${places} ${unit} higher${oneSpot ? "" : " overall"}.`;
}

/** Against the person's own picks: who usually goes before the pick that the first of them
 * reaches. */
function spotWords(chosen: readonly BoardPlayer[], picks: readonly Pick[]): string {
  const at = chosen.map((p) => usualPick(p) ?? Infinity);
  const soonest = Math.min(...at);
  const pick = picks.find((mine) => mine.pickNo >= soonest);
  if (pick === undefined) return "";
  const name = namer(chosen);
  const gone = chosen.filter((_, i) => (at[i] as number) < pick.pickNo);
  const yours = `your pick at ${pickName(pick)}`;
  if (gone.length === chosen.length)
    return `${chosen.length === 2 ? "Both" : "All three"} usually go before ${yours}.`;
  if (gone.length === 0) return `None of them is usually gone before ${yours}.`;
  const names = gone.map(name).join(" and ");
  return `Only ${names} usually ${gone.length === 1 ? "goes" : "go"} before ${yours}.`;
}

/** How the market treats the one we rank higher beside the other: picks, or dollars. */
function marketWords(chosen: readonly BoardPlayer[], about: CompareAbout): string {
  const of = about.price ?? usualPick;
  const sorted = [...chosen].sort((a, b) => a.valueRank - b.valueRank);
  const numbers = sorted.map(of);
  if (numbers.some((n) => n === null)) return "";
  const name = namer(chosen);
  if (chosen.length > 2) {
    const at = bestOf(numbers, about.price === null);
    const who = sorted[at];
    if (who === undefined) return "";
    return about.price === null
      ? `Of the three, ${name(who)} usually goes first.`
      : `Of the three, ${name(who)} usually costs the most.`;
  }
  const by = Math.round((numbers[1] as number) - (numbers[0] as number));
  const n = Math.abs(by);
  if (about.price !== null) {
    if (n === 0) return "They usually cost about the same.";
    return `${name(sorted[0] as BoardPlayer)} usually costs $${n} ${by < 0 ? "more" : "less"}.`;
  }
  if (n === 0) return "They usually go at about the same pick.";
  const picks = n === 1 ? "pick" : "picks";
  return `${name(sorted[0] as BoardPlayer)} usually goes ${n} ${picks} ${by > 0 ? "earlier" : "later"}.`;
}

/** One or two sentences over the comparison. */
export function compareWords(chosen: readonly BoardPlayer[], about: CompareAbout): string[] {
  if (chosen.length < 2) return [];
  const free = chosen.every((p) => !about.kept(p));
  const known = about.price !== null || chosen.every((p) => usualPick(p) !== null);
  let market = "";
  if (free && known) market = spotWords(chosen, about.picks) || marketWords(chosen, about);
  return [rankWords(chosen, about), market].filter((words) => words !== "");
}
