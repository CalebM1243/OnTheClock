/** "J. Gibbs", "A. St. Brown"; a defense (or a single word) keeps its whole name. */
export function shortName(name: string, position: string | null): string {
  const [first, ...rest] = name.split(" ");
  if (position === "DEF" || first === undefined || rest.length === 0) return name;
  return `${first.charAt(0)}. ${rest.join(" ")}`;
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
