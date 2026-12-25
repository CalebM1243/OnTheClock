/** What to call the league a saved setup came from. */
import { loadChoice } from "../league/load";
import type { LeagueSetup } from "./league-setup";

/** By name, never by its number: an ESPN league's name is kept with the setup, a Sleeper
 * league's by the League page it was chosen on. */
export function namedLeague(
  source: LeagueSetup["source"],
  storage: Parameters<typeof loadChoice>[0],
): string {
  if (source.kind === "typed") return "Your league";
  if (source.kind === "espn") return source.name ?? "ESPN league";
  try {
    const choice = loadChoice(storage);
    if (choice?.leagueId === source.id && choice.name !== undefined) return choice.name;
  } catch {
    // Blocked storage: the platform's name stands in.
  }
  return "Sleeper league";
}
