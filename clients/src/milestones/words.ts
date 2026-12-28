/** A mark in words: "He needs 43 yards for 1,000 rushing yards. He has averaged 61." */
import type { MilestoneMark } from "../core/api.gen";

/** What one of a stat is called, and several. */
const UNITS: Readonly<Record<MilestoneMark["stat"], readonly [string, string]>> = {
  rush_yd: ["rushing yard", "rushing yards"],
  rec_yd: ["receiving yard", "receiving yards"],
  pass_yd: ["passing yard", "passing yards"],
  td: ["touchdown", "touchdowns"],
  pass_td: ["passing touchdown", "passing touchdowns"],
  rec: ["catch", "catches"],
};

const number = (value: number): string => value.toLocaleString("en-US");

export function count(value: number, stat: MilestoneMark["stat"]): string {
  const [one, many] = UNITS[stat];
  return `${number(value)} ${value === 1 ? one : many}`;
}

/** Yards to the whole yard; a touchdown or a catch to one decimal. */
function average(mark: MilestoneMark): string {
  const yards = mark.stat.endsWith("_yd");
  return number(yards ? Math.round(mark.average) : mark.average);
}

const left = (games: number): string => (games === 1 ? "One game left." : `${games} games left.`);

export const reached = (mark: MilestoneMark): boolean => mark.kind !== "pace" && mark.missing === 0;

/** What the mark is: "1,000 rushing yards", "40,000 career passing yards". */
function target(mark: MilestoneMark): string {
  const words = count(mark.mark, mark.stat);
  return mark.kind === "career" ? words.replace(" ", " career ") : words;
}

/** What is missing, without saying the kind again: the target after it does. */
const short = (value: number, stat: MilestoneMark["stat"]): string =>
  count(value, stat).replace(/ (rushing|receiving|passing)\b/, "");

export function sentence(mark: MilestoneMark): string {
  const { kind, stat, have, missing } = mark;
  // A best season is said by the number to beat, one under the mark.
  const best = count(mark.mark - 1, stat);
  if (reached(mark)) {
    return kind === "best"
      ? `Passed his best season of ${best}. He has ${number(have)}.`
      : `Reached ${target(mark)}. He has ${number(have)}.`;
  }
  if (kind === "pace") {
    return (
      `On course for ${target(mark)}: he has ${number(have)} and averages ` +
      `${average(mark)}. ${left(mark.gamesLeft)}`
    );
  }
  const wanted =
    kind === "best"
      ? `He needs ${short(missing, stat)} to pass his best season of ${number(mark.mark - 1)}.`
      : `He needs ${short(missing, stat)} for ${target(mark)}.`;
  return `${wanted} He has averaged ${average(mark)}. ${left(mark.gamesLeft)}`;
}

/** How full the bar is, in hundredths. */
export const share = (mark: MilestoneMark): number =>
  Math.min(100, Math.floor((mark.have / mark.mark) * 100));
