/** A keeper league before its draft, as the league's format answer gives it: who is kept. */
export interface Keeping {
  /** The kept players' ids; none while they aren't known. */
  readonly kept: readonly string[];
  /** Its rosters still hold last season's players: nobody is marked, and pages say so. */
  readonly unset: boolean;
}

export const KEEPERS_UNSET = "Keepers aren't set yet.";

const MAX_KEPT = 2560;

/** `null` unless `body` says the league is a keeper league. */
export function keepingOf(body: unknown): Keeping | null {
  if (typeof body !== "object" || body === null) return null;
  const value = body as Record<string, unknown>;
  if (value.leagueKind !== "keeper") return null;
  const kept = Array.isArray(value.kept)
    ? value.kept.slice(0, MAX_KEPT).filter((id): id is string => typeof id === "string")
    : [];
  return { kept, unset: value.keepersUnset === true };
}
