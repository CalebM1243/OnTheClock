/** Whether a free player would help, in words: in his own view (WouldHelp.tsx), and where
 * search answers "drop Pacheco for Tuten". Nothing is added to the server's answer. */
import type { SwapAnswer } from "../core/api.gen";
import { howToAdd, signed } from "../league/move-row";
import type { RowTag } from "../league/PlayerRow";
import { nextWeeks } from "../league/weeks";
import type { Named } from "./Tap";

export interface HelpWords {
  readonly line: string;
  /** What he adds, beside the line ("+7.3 pts"), and over which weeks. */
  readonly points: string | null;
  readonly span: string | null;
  readonly under: string | null;
  /** Who `under` names, to open from there. */
  readonly who?: readonly (Named | null | undefined)[];
  /** How he can be had, for a player worth having. */
  readonly tag?: RowTag | undefined;
}

/** Who makes room for him, as the Waivers rows say it. */
function room(answer: SwapAnswer): string {
  if (answer.toIr !== null) return `Move ${answer.toIr.name} to IR`;
  return answer.drop !== null ? `Drop ${answer.drop.name}` : "Into an open spot";
}

/** For whom a small gain would be, or where it would go. */
function small(answer: SwapAnswer): string {
  const instead =
    answer.toIr === null && answer.drop !== null ? `For ${answer.drop.name}` : room(answer);
  return `Under what we'd suggest. ${instead}.`;
}

function noHelp(answer: SwapAnswer, scores: boolean): HelpWords {
  const { position } = answer.add;
  // Hurt or done for the year, he is no worse than your players: he just won't play.
  const why = scores
    ? position === null
      ? null
      : `Your players at ${position} are as good or better.`
    : "No points are expected from him in the weeks we count.";
  return { line: "He wouldn't help your lineup", points: null, span: null, under: why };
}

/** The answer in words; null where there is none to give (a team that is out, a player whose
 * worth can't be told). `scores`: points are expected from him in some week that counts. */
export function helpWords(answer: SwapAnswer, scores = true): HelpWords | null {
  const { gain, allowed, clearsFloor } = answer;
  if (!allowed) {
    if (gain === null) return null;
    const [why] = answer.reasons;
    return { line: "He can't be added", points: null, span: null, under: why ?? null };
  }
  if (gain === null || gain <= 0) return noHelp(answer, scores);
  const worth = { points: signed(gain), span: nextWeeks(answer.weeks) };
  const [tag] = howToAdd(answer.addable, answer.add.name);
  const who = [answer.toIr, answer.drop];
  if (clearsFloor === true)
    return { line: "Worth adding", ...worth, under: room(answer), who, tag };
  // A guillotine league's own rule has no least gain to be under.
  if (clearsFloor === null)
    return { line: "He would help", ...worth, under: room(answer), who, tag };
  return { line: "A small help", ...worth, under: small(answer), who };
}
