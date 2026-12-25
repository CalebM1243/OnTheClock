/** "J. Gibbs", "A. St. Brown"; a defense (or a single word) keeps its whole name. */
export function shortName(name: string, position: string | null): string {
  const [first, ...rest] = name.split(" ");
  if (position === "DEF" || first === undefined || rest.length === 0) return name;
  return `${first.charAt(0)}. ${rest.join(" ")}`;
}
