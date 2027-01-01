/** What a judged trade is said to be, in words: on Trades, and where search answers "Gibbs
 * for Bijan?". Apart from the page's drawing, so that search doesn't load it. */
import type { TradeAnalysisOut } from "../core/api.gen";
import { EVEN_POINTS } from "../core/even";
import type { Tone } from "./TeamRow";

export function toneFor(value: number): Tone {
  return Math.abs(value) < EVEN_POINTS ? "flat" : value > 0 ? "up" : "down";
}

/** The trade in two or three words for the person. */
export function verdictWords(value: number): string {
  const tone = toneFor(value);
  return tone === "flat"
    ? "About even for you"
    : tone === "up"
      ? "Better for you"
      : "Worse for you";
}

/** The time a gain covers, said the same way on every page (#1473). */
export function timeWords(weeks: number): string {
  return weeks === 1 ? "this week" : `next ${weeks} weeks`;
}

/** Below this, real trades went the number's way little more often than a coin. */
const COIN_FLIP = 0.55;

/** How sure to be: how often real trades like this one went the way the number says. With
 * `you` (the person's team, when it is in the trade) the side ahead is named, so the odds
 * are not read as theirs when both teams gain. */
export function confidenceLine(analysis: TradeAnalysisOut, you: string | null = null): string {
  const { confidence } = analysis;
  const percent = `${Math.round(confidence.rate * 100)}%`;
  if (confidence.rate < COIN_FLIP) {
    return `Close to even. Real trades this close went the way the number said only ${percent} of the time: about a coin flip.`;
  }
  const ahead = analysis.sides.find((side) => side.teamId === confidence.favoured);
  if (analysis.sides.some((side) => side.teamId === you)) {
    const who = you === confidence.favoured ? "you" : (ahead?.label ?? "the other team");
    return `In past trades this lopsided, the side ahead (here ${who}) came out ahead ${percent} of the time.`;
  }
  return `${ahead?.label ?? "One side"} is ahead by ${confidence.gap.toFixed(0)} points on this number, ${timeWords(analysis.weeksCounted)}. In real trades this lopsided, with about as many weeks left and players moving, the side ahead came out ahead ${percent} of the time.`;
}
