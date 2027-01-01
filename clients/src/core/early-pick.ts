/** A kicker, a defense or a second quarterback suggested while there is still time looks
 * like a mistake, so the card says why it isn't (issue #2821). Words only. */
import type { DraftContext } from "./api.gen";
import { defenderSpotsIn } from "./idp";
import { rookieDraft } from "./rookie";

export type EarlyPick = "K" | "DEF" | "QB2";

export const EARLY_HEADINGS: Readonly<Record<EarlyPick, string>> = {
  K: "Why a kicker now",
  DEF: "Why a defense now",
  QB2: "Why a second quarterback now",
};

/** Over the reasons instead when he is likely to last and a running back, receiver or tight
 * end is level with him: reasons for taking him now would argue against themselves. */
export const WAIT_HEADINGS: Readonly<Record<EarlyPick, string>> = {
  K: "The kicker can wait",
  DEF: "The defense can wait",
  QB2: "A second quarterback can wait",
};

/** What `earlyPick` reads of the best option. */
interface Picked {
  readonly position: string | null;
  readonly role: string;
  readonly depth: number | null;
}

/** Which of the three he is, or null. A kicker or defense is early when he would start and
 * the picks left (this one included) are more than the open starting spots and one. A
 * second quarterback is the first backup where the league starts only one. */
export function earlyPick(
  best: Picked,
  open: Readonly<Record<string, number | undefined>>,
  picksLeft: number,
  slots: Readonly<Record<string, number | undefined>>,
): EarlyPick | null {
  if (best.position === "K" || best.position === "DEF") {
    const spots = Object.entries(open).reduce(
      (sum, [slot, n]) => (slot === "BN" ? sum : sum + (n ?? 0)),
      0,
    );
    return best.role !== "starter" || picksLeft <= spots + 1 ? null : best.position;
  }
  const oneQuarterback = slots.QB === 1 && (slots.SUPER_FLEX ?? 0) === 0;
  const second = best.position === "QB" && best.role !== "starter" && best.depth === 1;
  return second && oneQuarterback ? "QB2" : null;
}

/** Whether this kind of draft is one where it is said at all: the advice's usual habits
 * don't hold in rookie, auction, best ball or guillotine drafts, and where defenders are
 * started we can't count the open spots. Dynasty drafts are ruled out by the caller. */
export function saysEarly(context: DraftContext): boolean {
  return (
    context.settings.draftType !== "auction" &&
    context.leagueKind !== "guillotine" &&
    !context.bestBall &&
    !rookieDraft(context) &&
    defenderSpotsIn(context.roster.slots) === 0
  );
}
