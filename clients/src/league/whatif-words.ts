/** What the season without some of the trades comes to, in a sentence or two. */
import type { WhatIfOut } from "../core/api.gen";
import { teamLabel, type TeamNames } from "./names";
import { record, type Standing, type Undone } from "./whatif-standings";

/** Wins a team would have over its real ones; a tie counts half. */
export const winsApart = (row: Standing, was: Standing): number =>
  row.wins + row.ties / 2 - (was.wins + was.ties / 2);

/** The regular season has been played. */
export const isOver = (whatif: WhatIfOut): boolean =>
  whatif.games.some((game) => game.week >= whatif.regularWeeks);

export interface Finding {
  readonly league: string;
  /** About the person's own team; `null` when it isn't known or every trade counts. */
  readonly you: string | null;
}

interface Ask {
  readonly whatif: WhatIfOut;
  readonly undone: Undone;
  readonly now: readonly Standing[];
  readonly real: readonly Standing[];
  readonly names: TeamNames;
  readonly mine?: number | null | undefined;
}

const capital = (words: string): string => words.charAt(0).toUpperCase() + words.slice(1);

/** "Without the trades", "Without 2 of the 5 trades", "Without the week 4 trade". */
function without(whatif: WhatIfOut, undone: Undone): string {
  const { trades } = whatif;
  if (undone.size === trades.length)
    return `Without the ${trades.length === 1 ? "trade" : "trades"}`;
  if (undone.size > 1) return `Without ${undone.size} of the ${trades.length} trades`;
  const [index] = undone;
  return `Without the week ${trades[index ?? 0]?.week} trade`;
}

/** "Rams", "Rams and you", "3 teams". */
function listed(teams: readonly Standing[], ask: Ask): string {
  if (teams.length > 2) return `${teams.length} teams`;
  return teams
    .map((t) => (t.team === ask.mine ? "you" : teamLabel(ask.names, t.team)))
    .sort((a, b) => Number(a === "you") - Number(b === "you"))
    .join(" and ");
}

export function finding(ask: Ask): Finding {
  const { whatif, undone, now, real } = ask;
  if (undone.size === 0) {
    return { league: "Every trade counts: this is the season as it was.", you: null };
  }
  const was = new Map(real.map((row) => [row.team, row]));
  const start = without(whatif, undone);
  const into = now.filter((row) => row.playoffs && was.get(row.team)?.playoffs === false);
  const out = now.filter((row) => !row.playoffs && was.get(row.team)?.playoffs === true);
  const changed = now.filter((row) => winsApart(row, was.get(row.team) ?? row) !== 0);
  return { league: `${start}, ${leagueWords()}`, you: yourWords() };

  function leagueWords(): string {
    if (into.length > 0) {
      const [made, missed] = isOver(whatif)
        ? ["would have made the playoffs", "would have missed them"]
        : ["would be in the playoffs", "would be out"];
      return `${listed(into, ask)} ${made} and ${listed(out, ask)} ${missed}.`;
    }
    if (changed.length === 0) return "every record would be the same.";
    const records = `${changed.length} ${changed.length === 1 ? "record" : "records"}`;
    if (whatif.playoffTeams === null) return `${records} would be different.`;
    return `the same teams would make the playoffs, but ${records} would be different.`;
  }

  function yourWords(): string | null {
    const row = now.find((one) => one.team === ask.mine);
    const real = row && was.get(row.team);
    if (row === undefined || real === undefined) return null;
    return record(row) === record(real)
      ? capital(`your record would still be ${record(real)}.`)
      : `You would be ${record(row)}, not ${record(real)}.`;
  }
}
