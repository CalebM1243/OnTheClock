/**
 * "Other drops", so that equal numbers don't hide the players behind them (issue #3097):
 * those whose number prints the same stand under one head, the one you would miss least
 * first. The page's own drop leads, whatever its points; who can't go stays last.
 */
import type { DropChoiceOut } from "../core/api.gen";

/** A change under this prints as 0.0. */
const NOTHING = 0.05;

/** "+0.3", "−10.2", "0.0": the pickup's worth with this player dropped. */
export function dropGain(gain: number): string {
  if (Math.abs(gain) < NOTHING) return "0.0";
  return `${gain > 0 ? "+" : "−"}${Math.abs(gain).toFixed(1)}`;
}

export function toneOf(gain: number): "up" | "down" | "flat" {
  return Math.abs(gain) < NOTHING ? "flat" : gain > 0 ? "up" : "down";
}

/** At least one choice under one number. */
export type DropGroup = [DropChoiceOut, ...DropChoiceOut[]];

/** What a choice's number prints as; who can't go has none, and is never grouped. */
const printed = (choice: DropChoiceOut): string | null =>
  choice.gain === null ? null : dropGain(choice.gain);

/** The choices in the order they stand: the server's numbers fall; the page's own drop
 * comes first, then within one number the fewest points a game first. */
export function orderDrops(choices: readonly DropChoiceOut[]): readonly DropChoiceOut[] {
  const ours = choices.find((c) => c.pages && c.gain !== null);
  const lead = ours === undefined ? null : printed(ours);
  const ourGroup = ([first]: DropGroup): number =>
    lead !== null && printed(first) === lead ? 1 : 0;
  return groupDrops(choices)
    .sort((a, b) => ourGroup(b) - ourGroup(a))
    .flatMap((group) =>
      [...group].sort(
        (a, b) => Number(b.pages) - Number(a.pages) || a.player.perGame - b.player.perGame,
      ),
    );
}

/** Runs of choices whose number prints the same; each who can't go is alone. */
export function groupDrops(choices: readonly DropChoiceOut[]): DropGroup[] {
  const groups: DropGroup[] = [];
  for (const choice of choices) {
    const last = groups.at(-1);
    const number = printed(choice);
    if (last !== undefined && number !== null && printed(last[0]) === number) last.push(choice);
    else groups.push([choice]);
  }
  return groups;
}
