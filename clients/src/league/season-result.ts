/** What a person's own season comes to, for the "Share my season" card (issue #1932). Apart
 * from the card, so the page can tell whether there is a button without loading the drawing.
 * Only the person's own team is in it: no other team's name can reach the picture. */
import type { Award, RecapInput } from "./recap-text";
import { buildAwards } from "./recap-text";

/** Awards that do not flatter: on the card only when the person ticks them. */
export const UNFLATTERING: ReadonlySet<string> = new Set(["worst-trade", "bench", "bust"]);

/** The finish is the card's headline, so these two are not awards on it. */
const HEADLINES: ReadonlySet<string> = new Set(["champion", "your-season"]);

export interface SeasonResult {
  readonly season: number | null;
  readonly team: number;
  readonly name: string;
  /** "Champions", "Missed the playoffs", "Out in the semifinals"; `null` before the
   * league is decided. */
  readonly finish: string | null;
  readonly record: string | null;
  readonly points: string | null;
  /** The person's own awards, the unflattering ones included, in the page's order. */
  readonly awards: readonly Award[];
}

function finishWords(input: RecapInput, you: number): string | null {
  const { finish } = input;
  if (!finish) return null;
  if (finish.champion.team === you) return "Champions";
  return finish.mine?.team === you ? finish.mine.state : null;
}

/** `null` when there is nothing worth a picture: no finish and no award to be glad of. */
export function seasonResult(input: RecapInput, you: number): SeasonResult | null {
  const finish = finishWords(input, you);
  const awards = buildAwards(input).filter((a) => a.team === you && !HEADLINES.has(a.id));
  if (finish === null && awards.every((a) => UNFLATTERING.has(a.id))) return null;
  const row = input.records?.find((r) => r.team === you);
  const ties = row !== undefined && row.ties > 0 ? `-${row.ties}` : "";
  return {
    season: input.season ?? null,
    team: you,
    name: input.teamName?.(you) ?? `Team ${you}`,
    finish,
    record: row === undefined ? null : `${row.wins}-${row.losses}${ties}`,
    points: row === undefined ? null : row.pointsFor.toFixed(1),
    awards,
  };
}
