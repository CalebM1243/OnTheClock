/**
 * Leagues that start individual defenders (DL, LB, DB, IDP flex). Handcuff doesn't rate
 * defenders; the pages say so before the draft and the panel says so during it. One place
 * for the words and for the count of open defender spots, so every page agrees.
 */

/** Slots that take individual defenders (a team D/ST is not one of them). */
export const DEFENDER_SLOTS: readonly string[] = ["DL", "LB", "DB", "IDP_FLEX"];

/** What every page before the draft says about such a league. */
export const IDP_NOTICE =
  "Your league starts defensive players (IDP). Handcuff doesn't rate them: it helps with " +
  "the other positions, and you pick your defenders yourself.";

/** The one line in the draft panel. */
export const IDP_PANEL_NOTE =
  "Your league starts defensive players (IDP). Handcuff doesn't rate them: pick your " +
  "defenders yourself.";

/** How many starting spots take defenders in a lineup (slot name to count). */
export function defenderSpotsIn(slots: Readonly<Record<string, number | undefined>>): number {
  return DEFENDER_SLOTS.reduce((sum, slot) => sum + (slots[slot] ?? 0), 0);
}

/** The open defender spots, as a sentence asks for them: "a DB and an IDP", "2 LBs".
 * Null with none open. */
export function defenderNeeds(
  openSlots: Readonly<Record<string, number | undefined>>,
): string | null {
  const needs = DEFENDER_SLOTS.flatMap((slot) => {
    const open = openSlots[slot] ?? 0;
    const name = slot === "IDP_FLEX" ? "IDP" : slot;
    if (open > 1) return [`${open} ${name}s`];
    return open === 1 ? [`${name === "DB" || name === "DL" ? "a" : "an"} ${name}`] : [];
  });
  return needs.length === 0 ? null : needs.join(needs.length > 2 ? ", " : " and ");
}

/** What a really empty defender spot says on the Lineup pages, for the league's own site: no
 * Waivers link. ESPN sends its own numbers for defenders, so there it isn't said that we
 * don't rate them. */
const DEFENDER_HOLES = {
  sleeper: "Pick a defender on Sleeper: we don't rate them.",
  espn: "Pick a defender on ESPN.",
  yahoo: "Pick a defender on Yahoo: we don't rate them.",
} as const;

export const defenderHole = (site: keyof typeof DEFENDER_HOLES | undefined): string =>
  site === undefined ? "Pick a defender on your league's site." : DEFENDER_HOLES[site];

/** Whether the site sends us its own numbers for defenders (ESPN does). There an empty
 * defender spot is like any other: the pages name the free player who fills it. */
export const ratesDefenders = (site: keyof typeof DEFENDER_HOLES | undefined): boolean =>
  site === "espn";

/** An empty spot we have no numbers to fill. */
export const unratedSpot = (slot: string, site: keyof typeof DEFENDER_HOLES | undefined): boolean =>
  DEFENDER_SLOTS.includes(slot) && !ratesDefenders(site);

/** Names as a sentence lists them: "A and B", "A, B, C". */
export const listed = (names: readonly string[]): string =>
  names.join(names.length > 2 ? ", " : " and ");

/** Why a trade offer isn't judged: players we have no numbers for are part of it. */
export function unratedWords(names: readonly string[]): string {
  return `We don't rate ${listed(names)}, so we can't say who this trade is better for.`;
}
