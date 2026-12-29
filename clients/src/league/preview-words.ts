/** The sentences and numbers of the Season preview (issue #2714), used by the page and by
 * the picture that is shared. */
import type { PreviewTeamOut, SeasonPreviewOut } from "../core/api.gen";

export const PLAINLY =
  "Worked out from projected points. In real leagues the draft decides less than people think.";

/** A chance as a whole percent; never a sure thing before a game is played. */
export function percent(chance: number): string {
  if (chance > 0 && chance < 0.005) return "under 1%";
  if (chance < 1 && chance > 0.995) return "over 99%";
  return `${Math.round(chance * 100)}%`;
}

function ordinal(n: number): string {
  const teen = n % 100 >= 11 && n % 100 <= 13;
  const end = teen ? "th" : (["th", "st", "nd", "rd"][n % 10] ?? "th");
  return `${n}${end}`;
}

export function finishText(team: PreviewTeamOut): string {
  const { finishBest, finishWorst } = team;
  return finishBest === finishWorst
    ? ordinal(finishBest)
    : `${ordinal(finishBest)} to ${ordinal(finishWorst)}`;
}

/** Likeliest first; where nobody has playoffs to reach, most projected wins first. */
export function inOrder(preview: SeasonPreviewOut): readonly PreviewTeamOut[] {
  return [...preview.teams].sort(
    (a, b) => (b.playoffs ?? 0) - (a.playoffs ?? 0) || b.wins - a.wins || a.team - b.team,
  );
}

export function recordNow(team: PreviewTeamOut): string {
  const { winsNow, lossesNow, tiesNow } = team;
  return `${winsNow}-${lossesNow}${tiesNow ? `-${tiesNow}` : ""}`;
}

/** The week 1 game between the two nearest in projected points; none when the platform
 * doesn't say who plays whom. */
export function closestGame(
  teams: readonly PreviewTeamOut[],
): readonly [PreviewTeamOut, PreviewTeamOut] | null {
  let found: readonly [PreviewTeamOut, PreviewTeamOut] | null = null;
  for (const team of teams) {
    const other = teams.find((t) => t.team === team.opponent);
    if (other === undefined || other.team < team.team) continue;
    const gap = Math.abs(team.points - other.points);
    if (found === null || gap < Math.abs(found[0].points - found[1].points))
      found = [team, other];
  }
  return found;
}
