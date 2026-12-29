/** The sample league (/app/sample/): the League page itself over a made-up league, with a
 * bar saying so. Its storage is its own and lasts only while the page is open, so nothing
 * done here reaches the person's real league. */
import type { JSX } from "preact";

import type { TextStore } from "../dashboard/remembered";
import { LeagueApp, type LeagueAppProps } from "../league/LeagueApp";
import { OnlyPages } from "../league/limit";
import { sampleFetch } from "./answers";
import { SAMPLE_PAGES, SAMPLE_SUNDAY } from "./pages";

/** Tuesday of week 10, before its games. */
export const SAMPLE_NOW = Date.UTC(2026, 10, 10, 18);

const LEAGUE_ID = "100000000000000002";

/** A browser that holds the sample league and nothing else. */
export function sampleStore(): TextStore {
  const kept = new Map<string, string>([
    // Not a key: the pages only need one to be there before they ask.
    [
      "ontheclock.dashboard.v1",
      JSON.stringify({ token: "s".repeat(24), draftId: null, slots: {} }),
    ],
    ["ontheclock.league.platform.v1", "sleeper"],
    [
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: LEAGUE_ID, username: "sundayscaries", name: "Sample League" }),
    ],
  ]);
  return {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
}

export function SampleBar({ sunday }: { readonly sunday?: boolean }): JSX.Element {
  return (
    <div class="otsm-bar" role="note">
      <p>This is a sample league with made-up players.</p>
      {sunday !== true && (
        // Your Sunday goes over all a person's leagues, so it has no row in a league's More.
        <a class="ot-btn" href={`#${SAMPLE_SUNDAY}`}>
          Your Sunday
        </a>
      )}
      <a class="ot-btn" href="/app/league/">
        Use your own league
      </a>
    </div>
  );
}

export function SampleApp(
  props: Pick<LeagueAppProps, "serverUrl" | "startHash" | "tabHistory" | "links">,
): JSX.Element {
  const storage = sampleStore();
  return (
    <>
      <SampleBar />
      <OnlyPages.Provider value={SAMPLE_PAGES}>
        <LeagueApp {...props} storage={storage} fetch={sampleFetch} now={() => SAMPLE_NOW} />
      </OnlyPages.Provider>
    </>
  );
}
