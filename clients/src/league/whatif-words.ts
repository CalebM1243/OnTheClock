/** What the season without some of the trades comes to, in a sentence. */
import type { WhatIfOut } from "../core/api.gen";
import { teamLabel, type TeamNames } from "./names";
import type { Standing, Undone } from "./whatif-standings";

/** Wins a team would have over its real ones; a tie counts half. */
export const winsApart = (row: Standing, was: Standing): number =>
  row.wins + row.ties / 2 - (was.wins + was.ties / 2);

/** The regular season has been played. */
export const isOver = (whatif: WhatIfOut): boolean =>
  whatif.games.some((game) => game.week >= whatif.regularWeeks);

interface Ask {
  readonly whatif: WhatIfOut;
  readonly undone: Undone;
  readonly now: readonly Standing[];
  readonly real: readonly Standing[];
  readonly names: TeamNames;
}

/** "Without the trades", "Without 2 of the 5 trades", "Without the week 4 trade". */
function without(whatif: WhatIfOut, undone: Undone): string {
  const { trades } = whatif;
  if (undone.size === trades.length)
    return `Without the ${trades.length === 1 ? "trade" : "trades"}`;
  if (undone.size > 1) return `Without ${undone.size} of the ${trades.length} trades`;
  const [index] = undone;
  return `Without the week ${trades[index ?? 0]?.week} trade`;
}

/** "Rams", "Rams and Hawks", "3 teams". */
function listed(teams: readonly Standing[], ask: Ask): string {
  if (teams.length > 2) return `${teams.length} teams`;
  return teams.map((t) => teamLabel(ask.names, t.team)).join(" and ");
}

export function finding(ask: Ask): string {
  const { whatif, undone, now, real } = ask;
  if (undone.size === 0) return "Every trade counts: this is the season as it was.";
  const was = new Map(real.map((row) => [row.team, row]));
  const start = without(whatif, undone);
  const into = now.filter((row) => row.playoffs && was.get(row.team)?.playoffs === false);
  const out = now.filter((row) => !row.playoffs && was.get(row.team)?.playoffs === true);
  if (into.length > 0) {
    const [made, missed] = isOver(whatif)
      ? ["would have made the playoffs", "would have missed them"]
      : ["would be in the playoffs", "would be out"];
    return `${start}, ${listed(into, ask)} ${made} and ${listed(out, ask)} ${missed}.`;
  }
  const changed = now.filter((row) => winsApart(row, was.get(row.team) ?? row) !== 0);
  if (changed.length === 0) return `${start}, every record would be the same.`;
  const records = `${changed.length} ${changed.length === 1 ? "record" : "records"}`;
  if (whatif.playoffTeams === null) return `${start}, ${records} would be different.`;
  return `${start}, the same teams would make the playoffs, but ${records} would be different.`;
}
