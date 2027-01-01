/** Who in the chosen league has each player: "Yours", "Free" or the team's name, from the
 * rosters Trades reads. A player we can't match says nothing rather than "Free". */
import type { SpotOut, TradeLeagueOut, TradePlayerOut } from "../core/api.gen";
import type { Platform } from "../league/load";

export const YOURS = "Yours";
export const FREE = "Free";

/** A name as it is compared, as the server does it: no case, punctuation or suffix. */
export function nameKey(name: string): string {
  return name
    .normalize("NFKD")
    .toLowerCase()
    .replace(/\p{M}/gu, "")
    .replace(/[.']/g, "")
    .replace(/-/g, " ")
    .replace(/[^a-z ]/g, " ")
    .replace(/\b(jr|sr|ii|iii|iv|v)\b/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export interface Owners {
  /** `null`: it can't be said of him. */
  readonly of: (player: SpotOut, position: string) => string | null;
  /** The club's defense. */
  readonly defense: (team: string, defenseId: string | null) => string | null;
}

const DEFENSE = new Set(["DEF", "DST", "D/ST"]);

export function ownersOf(league: TradeLeagueOut, platform: Platform): Owners {
  const byId = new Map<string, string>();
  const byName = new Map<string, string>();
  const defenses = new Map<string, string>();
  for (const team of league.teams) {
    const word = team.mine ? YOURS : team.label;
    for (const p of team.players) {
      byId.set(p.playerId, word);
      byName.set(`${nameKey(p.name)}|${p.position ?? ""}`, word);
      if (isDefense(p) && p.team !== null) defenses.set(p.team, word);
    }
  }
  const espn = platform === "espn";
  return {
    of: (player, position) => {
      const id = espn ? (player.espnId === null ? null : String(player.espnId)) : player.playerId;
      const found = id === null ? undefined : byId.get(id);
      if (found !== undefined) return found;
      // ESPN leagues name players by ESPN's number, which Sleeper's list may not have.
      if (id !== null) return FREE;
      return byName.get(`${nameKey(player.name)}|${position}`) ?? null;
    },
    defense: (team, defenseId) => {
      if (!espn) return defenseId === null ? null : (byId.get(defenseId) ?? FREE);
      return defenses.get(team) ?? FREE;
    },
  };
}

function isDefense(player: TradePlayerOut): boolean {
  return DEFENSE.has(player.position ?? "");
}
