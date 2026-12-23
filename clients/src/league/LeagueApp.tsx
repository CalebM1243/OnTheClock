/**
 * The league page (/app/league/): platform and tab buttons, then the chosen tab's panel.
 * The tabs themselves are listed in tabs.ts.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered } from "../dashboard/remembered";
import { chooseLinked, parseDeepLink } from "./deep-link";
import { loadPlatform, savePlatform, type Platform } from "./load";
import { OpponentsGate } from "./OpponentsGate";
import { TabBar } from "./TabBar";
import { TABS } from "./tabs";
import type { LeagueAppProps } from "./types";
import { PageHeader } from "../site/PageHeader";

export type { LeagueAppProps } from "./types";
export { AdviceView, autoRefreshMs, playerLabel, trendWorth } from "./Waivers";

export function LeagueApp(props: LeagueAppProps): JSX.Element {
  const { storage, links } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [platform, setPlatform] = useState<Platform>(() => loadPlatform(storage));
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  const [view, setView] = useState<string>(TABS[0]?.id ?? "");
  // Counts tapped alerts, so a tab already open reads the linked league again.
  const [opened, setOpened] = useState(0);
  useEffect(() => {
    const open = (hash: string): void => {
      const link = parseDeepLink(hash);
      if (link === null) return;
      chooseLinked(storage, link);
      setPlatform(loadPlatform(storage));
      setView(link.tab);
      setOpened((n) => n + 1);
    };
    return links?.(open);
  }, [links, storage]);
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
      <TabBar tabs={TABS} view={view} onPick={setView} />
      <OpponentsGate
        key={opened}
        {...props}
        platform={platform}
        token={token}
        onKey={useKey}
        tab={TABS.find((tab) => tab.id === view) ?? TABS[0]}
      />
    </div>
  );
}
