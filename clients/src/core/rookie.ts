/** Its own module: the start of the page needs it, and not the rest of the team sheet. */
import type { DraftContext } from "./api.gen";

/** A dynasty league's yearly draft of new players, decided from the same facts as the
 * server's `dynasty_kind`: only rookies offered, or too few rounds to fill one lineup.
 * The team is more than these picks, so nothing counts them against the roster (#1577). */
export function rookieDraft(context: DraftContext): boolean {
  if (context.settings.playerPool === "rookies") return true;
  const starters = Object.entries(context.roster.slots).reduce(
    (sum, [slot, n]) => sum + (slot === "BN" ? 0 : (n ?? 0)),
    0,
  );
  return context.leagueKind === "dynasty" && context.settings.rounds < starters;
}
