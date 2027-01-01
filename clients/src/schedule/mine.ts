/** Your players by club, from the chosen league's rosters. */
import type { TradeLeagueOut, TradePlayerOut } from "../core/api.gen";

export type Mine = ReadonlyMap<string, readonly TradePlayerOut[]>;

export function mineByClub(league: TradeLeagueOut): Mine {
  const found = new Map<string, TradePlayerOut[]>();
  for (const player of league.teams.find((t) => t.mine)?.players ?? []) {
    if (player.team === null) continue;
    const club = player.team === "WSH" ? "WAS" : player.team === "JAC" ? "JAX" : player.team;
    found.set(club, [...(found.get(club) ?? []), player]);
  }
  return found;
}
