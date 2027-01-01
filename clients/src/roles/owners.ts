/** Who has each player in the person's own league, from the rosters Trades reads. */
import type { TradeLeagueOut } from "../core/api.gen";

export type Owner =
  | { readonly kind: "free" }
  | { readonly kind: "mine" }
  | { readonly kind: "theirs"; readonly team: string };

interface Named {
  readonly playerId: string;
  readonly espnId: number | null;
  readonly name: string;
}

const plain = (name: string): string => name.toLowerCase().replace(/[^a-z]/g, "");

/** A lookup over the league's rosters. ESPN numbers its players its own way, so an ESPN
 * league is matched by ESPN's number, or by name where Sleeper's list has no number. */
export function ownersOf(league: TradeLeagueOut, espn: boolean): (player: Named) => Owner {
  const byId = new Map<string, Owner>();
  const byName = new Map<string, Owner>();
  for (const team of league.teams) {
    const owner: Owner = team.mine ? { kind: "mine" } : { kind: "theirs", team: team.label };
    for (const player of team.players) {
      byId.set(player.playerId, owner);
      byName.set(plain(player.name), owner);
    }
  }
  return (player) => {
    const id = espn ? String(player.espnId ?? "") : player.playerId;
    const found = byId.get(id) ?? (espn ? byName.get(plain(player.name)) : undefined);
    return found ?? { kind: "free" };
  };
}
