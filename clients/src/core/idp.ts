/**
 * Leagues that start individual defenders (DL, LB, DB, IDP flex). OnTheClock doesn't rate
 * defenders; the pages say so before the draft and the panel says so during it. One place
 * for the words and for the count of open defender spots, so every page agrees.
 */

/** Slots that take individual defenders (a team D/ST is not one of them). */
export const DEFENDER_SLOTS: readonly string[] = ["DL", "LB", "DB", "IDP_FLEX"];

/** What every page before the draft says about such a league. */
export const IDP_NOTICE =
  "Your league starts defensive players (IDP). OnTheClock doesn't rate them: it helps with " +
  "the other positions, and you pick your defenders yourself.";

/** The one line in the draft panel. */
export const IDP_PANEL_NOTE =
  "Your league starts defensive players (IDP). OnTheClock doesn't rate them: pick your " +
  "defenders yourself.";

/** How many starting spots take defenders in a lineup (slot name to count). */
export function defenderSpotsIn(slots: Readonly<Record<string, number | undefined>>): number {
  return DEFENDER_SLOTS.reduce((sum, slot) => sum + (slots[slot] ?? 0), 0);
}

/** What a really empty defender spot says on the Lineup pages: no Waivers link, we don't rate them. */
export const DEFENDER_HOLE = "Pick a defender on Sleeper: we don't rate them.";
