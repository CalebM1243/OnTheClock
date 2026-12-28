/** Who in a league has each player: "Yours", "Free" or the team's name, from the rosters
 * Trades reads. A player we can't match says nothing rather than "Free". */
import type { TradeLeagueOut, TradePlayerOut } from "./api.gen";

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

export interface Wanted {
  readonly name: string;
  /** Sleeper's id, which Sleeper and Yahoo leagues name players by; null when unknown. */
  readonly playerId: string | null;
  readonly espnId: number | null;
}

export interface Owners {
  /** `null`: it can't be said of him. */
  readonly of: (player: Wanted, position: string) => string | null;
  /** The club's defense. */
  readonly defense: (team: string, defenseId: string | null) => string | null;
}

const DEFENSE = new Set(["DEF", "DST", "D/ST"]);

export function ownersOf(league: TradeLeagueOut, platform: string): Owners {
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
      // The name too before saying "Free": a roster can hold him under another id.
      const found =
        (id === null ? undefined : byId.get(id)) ??
        byName.get(`${nameKey(player.name)}|${position}`);
      if (found !== undefined) return found;
      return id === null ? null : FREE;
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
