/** ADP as the draft rooms say it: round.pick for a league of `teams`, e.g. "3.05". */
export function roundPick(adp: number | null, teams: number): string {
  if (adp === null || adp < 1) return "–";
  const pick = Math.round(adp);
  const round = Math.floor((pick - 1) / teams) + 1;
  const inRound = ((pick - 1) % teams) + 1;
  return `${round}.${String(inRound).padStart(2, "0")}`;
}
