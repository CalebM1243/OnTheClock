/** "J. Gibbs", "A. St. Brown"; a defense (or a single word) keeps its whole name. */
export function shortName(name: string, position: string | null): string {
  const [first, ...rest] = name.split(" ");
  if (position === "DEF" || first === undefined || rest.length === 0) return name;
  return `${first.charAt(0)}. ${rest.join(" ")}`;
}

/** "Rams" for "Los Angeles Rams" or "Rams D/ST": a defense's club, which every NFL club
 * says in its last word. */
export function clubName(name: string): string {
  const words = name.replace(/ (?:D\/?ST|DEF|Defense)$/i, "").split(" ");
  return words.at(-1) ?? name;
}

/** `shortName` for the draft room, where "New England Patriots" has no room. */
export function draftName(name: string, position: string | null): string {
  return position === "DEF" ? clubName(name) : shortName(name, position);
}

/** What fits under a face: the last name, or a defense's club. */
export function lastName(player: {
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
}): string {
  if (player.position === "DEF") return player.team ?? player.name;
  const [first = "", ...rest] = player.name.split(" ");
  return rest.length === 0 ? first : rest.join(" ");
}
