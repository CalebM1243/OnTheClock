/** What to call the league a saved setup came from. */
import { loadChoice } from "../league/load";
import { leagueLabel, type LeagueSetup } from "./league-setup";

/** By name, never by its number: the one kept with the setup, or for a Sleeper league the
 * one the League page chose it by. */
export function namedLeague(
  source: LeagueSetup["source"],
  storage: Parameters<typeof loadChoice>[0],
): string {
  if (source.kind === "sleeper" && source.name === undefined) {
    try {
      const choice = loadChoice(storage);
      if (choice?.leagueId === source.id && choice.name !== undefined) return choice.name;
    } catch {
      // Blocked storage: the platform's name stands in.
    }
  }
  return leagueLabel(source);
}
