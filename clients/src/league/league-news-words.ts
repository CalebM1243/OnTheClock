/** The sentences of "This week in your league": what happened and whose the player is. Facts
 * only: nothing says whether a change is good or bad. */
import type { LeagueNewsRow } from "../core/api.gen";
import { changeWords } from "../site/change-words";

const WORDS_OF = {
  club: "club",
  gone: "club",
  starter: "depth",
  not_starter: "depth",
  hurt: "injury",
  back: "injury",
} as const;

export function whatHappened(row: LeagueNewsRow): string {
  if (row.kind === "rose" || row.kind === "fell") {
    const way = row.kind === "rose" ? "earlier" : "later";
    return `Now picked a round or more ${way} than a week before.`;
  }
  if (row.kind === "rookie") {
    return `A rookie ${row.position}, drafted by ${row.after}, where ${row.beside} plays.`;
  }
  const { before, after } = row;
  return changeWords({ kind: WORDS_OF[row.kind], before, after }, row.position);
}

/** "Yours, round 7", "Team Alpha, round 2", or who picked him up and who drafted him. */
export function whose(row: LeagueNewsRow): string {
  const round = row.round === null ? "" : `round ${row.round}`;
  if (row.draftedBy !== null) {
    const who = row.mine ? "Yours" : row.team;
    return `${who} (drafted by ${row.draftedBy}${round === "" ? "" : `, ${round}`})`;
  }
  const who = row.mine ? "Yours" : row.team;
  const words = round === "" ? who : `${who}, ${round}`;
  // A rookie belongs to nobody: the line is about the man already there.
  return row.kind === "rookie" ? `${row.beside}: ${words}` : words;
}
