/** Where a league page's "Practice" goes: Practice opens on that league (a Sleeper one as
 * `?league=`, an ESPN one as `?espn=`), or on its own settings when the league isn't known. */
export function practiceHref(
  platform: "espn" | "sleeper",
  leagueId: string | null | undefined,
): string {
  if (leagueId === undefined || leagueId === null) return "/app/practice/";
  return `/app/practice/?${new URLSearchParams({ [platform === "espn" ? "espn" : "league"]: leagueId })}`;
}
