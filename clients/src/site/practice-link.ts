/** Where a league page's "Practice" goes: Practice opens on that league (a Sleeper one as
 * `?league=`, an ESPN one as `?espn=`), or on "Your league" (a Yahoo one, not read there yet, or none known). */
export function practiceHref(
  platform: "espn" | "sleeper" | "yahoo",
  leagueId: string | null | undefined,
): string {
  // The draft prep pages don't read Yahoo yet: Practice opens on its own settings.
  if (platform === "yahoo" || leagueId === undefined || leagueId === null) return "/app/practice/";
  return `/app/practice/?${new URLSearchParams({ [platform === "espn" ? "espn" : "league"]: leagueId })}`;
}
