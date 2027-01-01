/** What to call the league a saved setup came from. */
import { chosenLeague, loadChoice } from "../league/load";
import { leagueLabel, type LeagueSetup } from "./league-setup";

/** By name, never by its number: the one kept with the setup, or the one the League page
 * chose a Sleeper or Yahoo league by. */
export function namedLeague(
  source: LeagueSetup["source"],
  storage: Parameters<typeof loadChoice>[0],
): string {
  if ((source.kind === "sleeper" || source.kind === "yahoo") && source.name === undefined) {
    try {
      const choice = chosenLeague(storage, source.kind);
      if (choice?.leagueId === source.id && choice.name !== undefined) return choice.name;
    } catch {
      // Blocked storage: the platform's name stands in.
    }
  }
  return leagueLabel(source);
}
