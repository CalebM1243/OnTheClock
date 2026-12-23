/**
 * The league page (/app/league/): the league bar (which league is read, "Switch
 * league"), the tab buttons, then the chosen tab's panel. The tabs themselves are listed
 * in tabs.ts. The open tab is kept in the browser's history (tab-history.ts).
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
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
import type { TabProps } from "./types";
import { BackToMore, MORE_ID, MoreList } from "./MoreList";
import { FIRST_TAB, MAIN_TABS, TABS, isMoreTab } from "./tabs";
import type { TabHistory } from "./tab-history";
import type { LeagueAppProps } from "./types";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";

export type { LeagueAppProps } from "./types";
export { AdviceView, autoRefreshMs, playerLabel, trendWorth } from "./Waivers";

/** A page to open: a tab, or the More list. Anything else opens the first tab. */
function knownTab(id: string | null | undefined): string {
  return id === MORE_ID || TABS.some((tab) => tab.id === id) ? (id as string) : FIRST_TAB.id;
}

/** The open tab, kept in the browser's history: Back and Forward move between tabs. */
function useOpenTab(tabHistory: TabHistory | undefined, linkedTab: string | null) {
  const [view, setView] = useState<string>(() => knownTab(linkedTab ?? tabHistory?.current()));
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

/** The access key, kept in the browser as it is set. */
function useRememberedKey(storage: TextStore): [string, (key: string) => void] {
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const set = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  return [token, set];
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

/** What the open page shows: the More list, or a tab (with a way back to More when it
 * was opened from there). */
function OpenPage(
  props: TabProps & { readonly view: string; readonly onOpen: (id: string) => void },
): JSX.Element {
  const { view, onOpen, ...shared } = props;
  if (view === MORE_ID) return <MoreList onPick={onOpen} />;
  return (
    <>
      {isMoreTab(view) && <BackToMore onBack={() => onOpen(MORE_ID)} />}
      <OpponentsGate
        {...shared}
        onOpenTab={onOpen}
        tab={TABS.find((tab) => tab.id === view) ?? FIRST_TAB}
      />
    </>
  );
}

/** An alert's link is read before the first draw (issue #1008): the page starts at the
 * linked league and tab, so nothing is read for the league used last and then again. The
 * address is kept until the address watcher hands it over once. */
function useStartLink(props: LeagueAppProps) {
  const [startLink] = useState(() => {
    const link = parseDeepLink(props.startHash ?? "");
    if (link !== null) chooseLinked(props.storage, link);
    return link;
  });
  const startHash = useRef(startLink === null ? null : (props.startHash ?? null));
  const handedOver = (hash: string): boolean => {
    const first = startHash.current === hash;
    if (first) startHash.current = null;
    return first;
  };
  return { startLink, handedOver };
}

export function LeagueApp(props: LeagueAppProps): JSX.Element {
  const { storage, links, tabHistory, serverUrl, fetch } = props;
  const [token, useKey] = useRememberedKey(storage);
  const { startLink, handedOver } = useStartLink(props);
  const [platform, setPlatform] = useState<Platform>(() => loadPlatform(storage));
  const [choice, setChoice] = useState<LeagueChoice | null>(() => loadChoice(storage));
  const [switching, setSwitching] = useState(false);
  const { view, open, show } = useOpenTab(tabHistory, startLink?.tab ?? null);
  // Counts league changes and tapped alerts: a tab already open reads the league again.
  const [epoch, setEpoch] = useState(0);
  const changed = (): void => {
    setSwitching(false);
    setEpoch((n) => n + 1);
  };
  useEffect(() => {
    const opened = (hash: string): void => {
      const link = parseDeepLink(hash);
      if (link === null) return;
      if (handedOver(hash)) return void show(link.tab); // acted on before the first draw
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
        <TabBar tabs={MAIN_TABS} view={view} onPick={open} />
        {needsLeague ? (
          <section class="ots-card" aria-labelledby="otl-pick-title">
            <h2 id="otl-pick-title">Choose your league</h2>
            <LeagueChooser {...chooser} />
          </section>
        ) : (
          <OpenPage
            key={epoch}
            {...props}
            platform={platform}
            token={token}
            onKey={useKey}
            view={view}
            onOpen={open}
          />
        )}
        <SiteFooter />
      </div>
    </KeyContext.Provider>
  );
}
