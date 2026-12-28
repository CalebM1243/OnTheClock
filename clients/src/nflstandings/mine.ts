/** The clubs your players are on, from the chosen league's rosters. */
import type { TradeLeagueOut } from "../core/api.gen";

export function myClubs(league: TradeLeagueOut): ReadonlySet<string> {
  const found = new Set<string>();
  for (const player of league.teams.find((t) => t.mine)?.players ?? []) {
    if (player.team === null) continue;
    found.add(player.team === "WSH" ? "WAS" : player.team === "JAC" ? "JAX" : player.team);
  }
  return found;
}
