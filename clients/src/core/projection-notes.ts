/** Which projections the advice stands on, in words: under the panel's advice and on the
 * printed cheat sheet, which loads no more of the panel than this. */
import type { ExpertRanksUsed, ServedAdvice } from "./api.gen";

/** The part of the source notes about the projections themselves: the stand-in season,
 * the expert ranks mixed in, and how old the numbers are. The printed cheat sheet uses it too. */
export function projectionNotes(served: ServedAdvice): string[] {
  const notes: string[] = [];
  const standsInFor = served.projections.standsInFor;
  if (standsInFor !== null && standsInFor !== undefined) {
    const used = served.projections.season;
    if (served.projections.unread) {
      const whose = used === null ? "last season's" : `${used}'s`;
      notes.push(`We couldn't read the ${standsInFor} projections. Using ${whose} for now.`);
    } else {
      // A draft held before its season is projected (a mock draft months ahead).
      notes.push(
        `Using ${used ?? "last season's"} projections: ${standsInFor} projections are not out yet.`,
      );
    }
  }
  const ranks = served.projections.expertRanks;
  if (ranks !== null && ranks !== undefined) notes.push(expertRanksNote(ranks));
  const days = served.projections.daysOld;
  if (days !== null && days !== undefined) {
    notes.push(`These projections were read ${days} ${days === 1 ? "day" : "days"} ago.`);
  }
  return notes;
}

/** Sent only by a server that mixes FantasyPros' expert ranks into draft advice. */
function expertRanksNote(ranks: ExpertRanksUsed): string {
  if (!ranks.used) {
    const why = ranks.reason ?? "there are none";
    return `FantasyPros expert ranks not used (${why}): Sleeper's projections alone.`;
  }
  const share = Math.round(ranks.weight * 100);
  const dated = ranks.scraped === null ? "" : ` of ${ranks.scraped}`;
  return `Projections: Sleeper ${100 - share}%, FantasyPros expert ranks${dated} ${share}%.`;
}
