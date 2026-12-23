/**
 * The league page (/app/league/): the league bar (which league is read, "Switch
 * league"), the tab buttons, then the chosen tab's panel. The tabs themselves are listed
 * in tabs.ts. The open tab is kept in the browser's history (tab-history.ts).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadRemembered, saveRemembered } from "../dashboard/remembered";
import { chooseLinked, parseDeepLink } from "./deep-link";
import { LeagueBar, LeagueChooser } from "./LeagueChooser";
import {
  ESPN_CHOICE_KEY,
  loadChoice,
  loadPlatform,
  loadUserLeagues,
  saveChoice,
  savePlatform,
  type LeagueChoice,
  type Platform,
} from "./load";
import { KeyContext } from "./NeedsKey";
import { OpponentsGate } from "./OpponentsGate";
import { TabBar } from "./TabBar";
import { TABS } from "./tabs";
import type { TabHistory } from "./tab-history";
import type { LeagueAppProps } from "./types";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";

export type { LeagueAppProps } from "./types";
export { AdviceView, autoRefreshMs, playerLabel, trendWorth } from "./Waivers";

const FIRST_TAB = TABS[0]?.id ?? "";

function knownTab(id: string | null | undefined): string {
  return TABS.some((tab) => tab.id === id) ? (id as string) : FIRST_TAB;
}

/** The open tab, kept in the browser's history: Back and Forward move between tabs. */
function useOpenTab(tabHistory: TabHistory | undefined) {
  const [view, setView] = useState<string>(() => knownTab(tabHistory?.current()));
  useEffect(() => tabHistory?.listen((tab) => setView(knownTab(tab))), [tabHistory]);
  const open = (id: string): void => {
    if (id === view) return;
    tabHistory?.push(id);
    setView(id);
  };
  const show = (id: string): void => {
    tabHistory?.replace(id);
    setView(id);
  };
  return { view, open, show };
}

/** A league saved before names were kept gets its name from the user's list, quietly. */
function useLeagueName(
  props: LeagueAppProps,
  token: string,
  choice: LeagueChoice | null,
  onNamed: (choice: LeagueChoice) => void,
): void {
  const { storage, fetch, serverUrl } = props;
  useEffect(() => {
    if (choice === null || choice.name !== undefined) return undefined;
    let live = true;
    void loadUserLeagues(fetch, serverUrl, token, choice.username).then((result) => {
      if (!live || result.kind !== "ok") return;
      const name = result.leagues.find((l) => l.leagueId === choice.leagueId)?.name;
      if (name === undefined || name === "") return;
      const named = { ...choice, name };
      saveChoice(storage, named);
      onNamed(named);
    });
    return () => {
      live = false;
    };
  }, [choice?.leagueId, choice?.username, choice?.name, token, fetch, serverUrl, storage]);
}

export function LeagueApp(props: LeagueAppProps): JSX.Element {
  const { storage, links, tabHistory, serverUrl, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [platform, setPlatform] = useState<Platform>(() => loadPlatform(storage));
  const [choice, setChoice] = useState<LeagueChoice | null>(() => loadChoice(storage));
  const [switching, setSwitching] = useState(false);
  const { view, open, show } = useOpenTab(tabHistory);
  // Counts league changes and tapped alerts: a tab already open reads the league again.
  const [epoch, setEpoch] = useState(0);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  const changed = (): void => {
    setSwitching(false);
    setEpoch((n) => n + 1);
  };
  useEffect(() => {
    const opened = (hash: string): void => {
      const link = parseDeepLink(hash);
      if (link === null) return;
      chooseLinked(storage, link);
      setPlatform(loadPlatform(storage));
      setChoice(loadChoice(storage));
      show(link.tab);
      changed();
    };
    return links?.(opened);
  }, [links, storage, tabHistory]);
  useLeagueName(props, token, choice, setChoice);

  const chooser = {
    serverUrl,
    storage,
    fetch,
    token,
    onKey: useKey,
    platform,
    choice,
    onPlatform: (next: Platform): void => {
      savePlatform(storage, next);
      setPlatform(next);
    },
    onSleeper: (next: LeagueChoice): void => {
      saveChoice(storage, next);
      setChoice(next);
      changed();
    },
    onEspn: (leagueId: string): void => {
      storage.setItem(ESPN_CHOICE_KEY, leagueId);
      changed();
    },
  };
  // A Sleeper league has to be chosen before any tab has anything to read: the chooser
  // takes the tab's place, so no tab has to send the person elsewhere.
  const needsLeague = platform === "sleeper" && choice === null;
  return (
    <KeyContext.Provider value={useKey}>
      <div class="ots-frame">
        <PageHeader page="league" title="league" />
        {!needsLeague && (
          <LeagueBar {...chooser} open={switching} onOpen={setSwitching} epoch={epoch} />
        )}
        <TabBar tabs={TABS} view={view} onPick={open} />
        {needsLeague ? (
          <section class="ots-card" aria-labelledby="otl-pick-title">
            <h2 id="otl-pick-title">Choose your league</h2>
            <LeagueChooser {...chooser} />
          </section>
        ) : (
          <OpponentsGate
            key={epoch}
            {...props}
            platform={platform}
            token={token}
            onKey={useKey}
            tab={TABS.find((tab) => tab.id === view) ?? TABS[0]}
          />
        )}
        <SiteFooter />
      </div>
    </KeyContext.Provider>
  );
}
