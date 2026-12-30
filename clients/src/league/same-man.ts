/**
 * Which players of several leagues are one man. Sites number players differently, so two
 * leagues' player is one man only where name, position and club all agree. Where one site has
 * two of them that agree, nothing says which is the other site's man, and each stays apart.
 */
import type { MyLeague } from "./all-leagues";
import type { Platform } from "./load";

/** A player as one league names him. */
export interface Who {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
  readonly injury: string | null;
}

export type Part = "starts" | "bench" | "against";
export interface Seen {
  readonly part: Part;
  readonly league: MyLeague;
  readonly player: Who;
}

const SUFFIX = /\s+(jr|sr|ii|iii|iv|v)$/;
/** The clubs the two sites write differently. */
const CLUBS: Readonly<Record<string, string>> = { WSH: "WAS", JAC: "JAX", LA: "LAR" };

const plain = (name: string): string =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9 ]/g, "")
    .trim()
    .replace(SUFFIX, "");

/** Who he is by name, position and club; `null` when one of them is missing. A defense is
 * its club: the sites name it "Kansas City Chiefs" and "Chiefs D/ST". */
function identity({ name, position, team }: Who): string | null {
  if (position === null || team === null) return null;
  const club = CLUBS[team] ?? team;
  return `${position} ${club} ${position === "DEF" ? "" : plain(name)}`;
}

const own = (seen: Seen): string => `${seen.league.platform}:${seen.player.playerId}`;

/** The sightings by man: across sites by identity, unless one site has two who share it. */
export function byMan<S extends Seen>(all: readonly S[]): ReadonlyMap<string, S[]> {
  const ids = new Map<string, Map<Platform, Set<string>>>();
  for (const seen of all) {
    const who = identity(seen.player);
    if (who === null) continue;
    const sites = ids.get(who) ?? new Map<Platform, Set<string>>();
    ids.set(who, sites);
    const mine = sites.get(seen.league.platform) ?? new Set<string>();
    sites.set(seen.league.platform, mine.add(seen.player.playerId));
  }
  const rows = new Map<string, S[]>();
  for (const seen of all) {
    const who = identity(seen.player);
    const sites = who === null ? undefined : ids.get(who);
    const shared = sites !== undefined && [...sites.values()].every((set) => set.size === 1);
    const key = who !== null && shared ? who : own(seen);
    rows.set(key, [...(rows.get(key) ?? []), seen]);
  }
  return rows;
}
