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
  const name = teamLabel(names, team);
  return team === mine && !name.endsWith(YOU) ? `${name}${YOU}` : name;
}

/** The names with " (you)" on the person's own team: every page that shows a name from
 * them then marks it (its disc takes the amber ring by the same words, issue #1316). */
export function markMine(names: TeamNames, mine: number | null | undefined): TeamNames {
  if (mine === null || mine === undefined) return names;
  return { ...names, [String(mine)]: `${teamLabel(names, mine)}${YOU}` };
}

export const YOU = " (you)";

/** The person's own side of a matchup: "You" when the team has no name of its own, since
 * "Team 3" says nothing about whose it is. */
export function ownName(name: string): string {
  return /^Team \d+$/.test(name) ? "You" : name;
}

/** `text` with one closing full stop: a name ending in "Jr." or "Sr." has it already. */
export function stopped(text: string): string {
  return text.endsWith(".") ? text : `${text}.`;
}

/** A title without its closing full stop, but keeping the one of "Jr." and "Sr.". */
export function bare(text: string): string {
  return text.replace(/(?<!\b[JS]r)\.$/, "");
}
