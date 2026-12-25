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

/** The person's own side of a matchup: "You" when the team has no name of its own, since
 * "Team 3" says nothing about whose it is. */
export function ownName(name: string): string {
  return /^Team \d+$/.test(name) ? "You" : name;
}
