/**
 * The league page (/app/league/): platform and tab buttons, then the chosen tab's panel.
 * The tabs themselves are listed in tabs.ts.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { loadRemembered, saveRemembered } from "../dashboard/remembered";
import { loadPlatform, savePlatform, type Platform } from "./load";
import { OpponentsGate } from "./OpponentsGate";
import { TABS } from "./tabs";
import type { LeagueAppProps } from "./types";
import { PageHeader } from "../site/PageHeader";

export type { LeagueAppProps } from "./types";
export { AdviceView, autoRefreshMs, playerLabel, trendWorth } from "./Waivers";

export function LeagueApp(props: LeagueAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [platform, setPlatform] = useState<Platform>(() => loadPlatform(storage));
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  const [view, setView] = useState<string>(TABS[0]?.id ?? "");
  const pick = (next: Platform): void => {
    savePlatform(storage, next);
    setPlatform(next);
  };
  return (
    <div class="ots-frame">
      <PageHeader page="league" title="league" />
      <div class="otl-platforms" role="group" aria-label="Platform">
        {(["sleeper", "espn"] as const).map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={platform === name}
            onClick={() => pick(name)}
          >
            {name === "sleeper" ? "Sleeper" : "ESPN"}
          </button>
        ))}
      </div>
      <div class="ot-tabbar" role="group" aria-label="Section">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            aria-pressed={view === tab.id}
            onClick={() => setView(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <OpponentsGate
        {...props}
        platform={platform}
        token={token}
        onKey={useKey}
        tab={TABS.find((tab) => tab.id === view) ?? TABS[0]}
      />
    </div>
  );
}
