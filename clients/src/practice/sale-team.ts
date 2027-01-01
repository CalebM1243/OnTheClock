/** Which team was meant by what was typed in "Who won him?": a team's number, "me", the
 * start of its name, or a part of it. */
export interface SaleTeam {
  readonly slot: number;
  readonly name: string;
}

export function teamMeant(
  typed: string,
  teams: readonly SaleTeam[],
  mine: number,
): SaleTeam | null {
  const text = typed.trim().toLowerCase();
  if (text === "") return null;
  if (text === "me" || text === "you") return teams.find((team) => team.slot === mine) ?? null;
  if (/^\d+$/.test(text)) return teams.find((team) => team.slot === Number(text)) ?? null;
  const name = (team: SaleTeam): string => team.name.toLowerCase();
  return (
    teams.find((team) => name(team) === text) ??
    teams.find((team) => name(team).startsWith(text)) ??
    teams.find((team) => name(team).includes(text)) ??
    null
  );
}
