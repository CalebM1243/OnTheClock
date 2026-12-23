/**
 * Team names for the League pages. The server sends only the name a manager gave the
 * team (never the manager's own name); a team without one is "Team N". Names are text:
 * they only ever go into the page as text nodes, never as markup.
 */

export type TeamNames = Readonly<Partial<Record<string, string>>> | undefined;

/** The team's own name where the platform gave one, else "Team 3". */
export function teamLabel(names: TeamNames, team: number): string {
  const name = names?.[String(team)];
  return name !== undefined && name.trim() !== "" ? name : `Team ${team}`;
}

/** As :func:`teamLabel`, with " (you)" on the person's own team (when the page knows it). */
export function teamLabelFor(names: TeamNames, team: number, mine: number | null): string {
  return `${teamLabel(names, team)}${team === mine ? " (you)" : ""}`;
}
