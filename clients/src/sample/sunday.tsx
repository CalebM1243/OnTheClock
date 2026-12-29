/** "Your Sunday" over the sample league: the page itself (sundayplan/), with the sample's
 * bar, answers and clock. */
import type { JSX } from "preact";

import { OnlyPages } from "../league/limit";
import { SundayPlanApp } from "../sundayplan/SundayPlanApp";
import { sampleFetch } from "./answers";
import { SAMPLE_PAGES } from "./pages";
import { SAMPLE_NOW, SampleBar, sampleStore } from "./SampleApp";

export function SampleSunday({ serverUrl }: { readonly serverUrl: string }): JSX.Element {
  return (
    // Club pages need signing in, so the games' logos aren't links here.
    <OnlyPages.Provider value={SAMPLE_PAGES}>
      <SampleBar sunday />
      <SundayPlanApp
        serverUrl={serverUrl}
        storage={sampleStore()}
        fetch={sampleFetch}
        now={() => SAMPLE_NOW}
        links={{
          back: { href: "#week", label: "Back to the league" },
          lineup: () => "#lineup",
        }}
      />
    </OnlyPages.Provider>
  );
}
