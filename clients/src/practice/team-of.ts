import type { Team } from "./load";

/** The one team that goes by the person's username, or null (they choose it). */
export function teamOf(teams: readonly Team[], user: string | null): string | null {
  const name = (user ?? "").trim().toLowerCase();
  if (name === "") return null;
  const mine = teams.filter((t) => t.name.trim().toLowerCase() === name);
  return mine.length === 1 ? (mine[0]?.teamId ?? null) : null;
}
