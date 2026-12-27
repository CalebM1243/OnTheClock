/** The lineup answer for a page that only wants this week's scores from it (Standings): the
 * one This week keeps, asked for only when none as new as the page's reading pace is kept,
 * and read again at that pace while shown. */
import { keptLineup } from "./kept";
import { type LiveRead, POLL_MS, useLiveRead } from "./keep-current";
import { livePaceMs } from "./live-pace";
import { chosenLeague } from "./load";
import { loadLineup, type LoadedLineup } from "./lineup-load";
import type { RosterAsking } from "./TeamRoster";
import type { TabProps } from "./types";

export function useWeekLineup(
  asking: RosterAsking,
  page: Pick<TabProps, "storage" | "now">,
  wanted: boolean,
): LiveRead<LoadedLineup> {
  const { fetch, serverUrl, token, platform, leagueId } = asking;
  const { storage, now } = page;
  const username = chosenLeague(storage, platform)?.username ?? asking.username ?? null;
  return useLiveRead<LoadedLineup>({
    key: wanted ? [serverUrl, token, platform, leagueId, username ?? ""].join("\u0000") : null,
    read: () => loadLineup(fetch, serverUrl, token, platform, leagueId, username),
    now,
    replaces: (answer) => answer.kind !== "problem" || answer.gone === true,
    pace: (shown) => (shown.kind === "ok" ? livePaceMs(shown.lineup, platform, now()) : null),
    kept: keptLineup({ storage, token, platform, leagueId, username }),
    keptWillDo: (answer, age) =>
      answer.kind === "ok" && age < (livePaceMs(answer.lineup, platform, now()) ?? POLL_MS),
    // A pull starts the page afresh, the season's records with it.
    pull: false,
  });
}
