/**
 * The league page (/app/league/): the league bar (which league is read, "Switch
 * league"), the tab buttons, then the chosen tab's panel. The tabs themselves are listed
 * in tabs.ts. The open tab is kept in the browser's history (tab-history.ts).
 */
import { SignInPage, useSignedOut } from "../site/SignInGate";
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { parseDeepLink } from "./deep-link";
import {
  rememberEspn,
  rememberLinked,
  rememberPlatform,
  rememberSleeper,
} from "../site/league-link";
import { LeagueBar } from "./LeagueChooser";
import {
  ESPN_CHOICE_KEY,
  espnLeagueWasKnown,
  loadChoice,
  loadEspnLeagues,
  loadPlatform,
  loadUserLeagues,
  saveChoice,
  TYPED_USER_KEY,
  type LeagueChoice,
  type Platform,
} from "./load";
import { KeyContext, LockContext } from "./NeedsKey";
import { StartPage } from "./StartPage";
import { OpponentsGate } from "./OpponentsGate";
import { TabBar } from "./TabBar";
import type { TabProps } from "./types";
import { BackToMore, MORE_ID, MORE_TITLE_ID, MoreList } from "./MoreList";
import { FIRST_TAB, MAIN_TABS, TABS, isMoreTab } from "./tabs";
import type { TabHistory } from "./tab-history";
import type { LeagueAppProps } from "./types";
import { PageHeader } from "../site/PageHeader";
import { PageTitle } from "../site/PageTitle";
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

/** The name of an open page: a tab's label, or "More" for the list. */
function tabLabel(view: string): string {
  return view === MORE_ID ? "More" : (TABS.find((tab) => tab.id === view) ?? FIRST_TAB).label;
}

/** The page's title (the open tab's name) over the four tab buttons. */
function Tabs(props: {
  readonly view: string;
  readonly onPick: (id: string) => void;
}): JSX.Element {
  const { view } = props;
  return <TabBar tabs={MAIN_TABS} view={view} onPick={props.onPick} />;
}

/** The browser title follows the open page: "Lineup - Handcuff", "More - Handcuff". */
function useTabTitle(view: string): void {
  useEffect(() => {
    if (typeof document === "undefined") return;
    document.title = `${tabLabel(view)} - Handcuff`;
  }, [view]);
}

/** The heading a page opened from More (or by a jump) puts keyboard focus on. */
const PAGE_HEADING = ".otl-tabs ~ h2, .otl-tabs ~ * h2:not(.ots-problem-title)";
const FOCUS_WAIT_MS = 5000;

/**
 * After a page is opened from inside the page (not with the four tab buttons, not on first
 * load, not by Back), focus moves to the page's first heading and the page is scrolled to the
 * top. The heading may not be there yet (a page that loads first shows its own heading), so
 * this waits for it, for a few seconds at most. `arm(page)` marks the page that is to take focus.
 */
function usePageFocus(view: string, frame: { readonly current: HTMLElement | null }) {
  // The page that is to take focus, not just "a page": an effect for an earlier page can run
  // late (a slow phone, or a quick second tap) and must not take the mark of the next one.
  const armed = useRef<string | null>(null);
  useEffect(() => {
    if (armed.current !== view) return undefined;
    armed.current = null;
    const root = frame.current;
    if (root === null) return undefined;
    const find = (): HTMLElement | null =>
      (view === MORE_ID ? root.querySelector<HTMLElement>(`#${MORE_TITLE_ID}`) : null) ??
      Array.from(root.querySelectorAll<HTMLElement>(PAGE_HEADING)).find(
        (h) => h.closest("footer") === null,
      ) ??
      null;
    const focusIt = (heading: HTMLElement): void => {
      if (!heading.hasAttribute("tabindex")) heading.setAttribute("tabindex", "-1");
      heading.focus({ preventScroll: true });
      globalThis.scrollTo?.(0, 0);
    };
    const now = find();
    if (now !== null) {
      focusIt(now);
      return undefined;
    }
    const watcher = new MutationObserver(() => {
      const found = find();
      if (found === null) return;
      watcher.disconnect();
      clearTimeout(timer);
      focusIt(found);
    });
    const timer = setTimeout(() => watcher.disconnect(), FOCUS_WAIT_MS);
    watcher.observe(root, { childList: true, subtree: true });
    return () => {
      watcher.disconnect();
      clearTimeout(timer);
    };
  }, [view]);
  return (page: string): void => {
    armed.current = page;
  };
}

/** The page's title and focus: the frame to put a ref on, and how a page opens from inside
 * the page (More, "‹ More", a jump), which takes focus; the tab buttons keep it. */
function usePageBehaviour(view: string, open: (id: string) => void) {
  const frame = useRef<HTMLDivElement>(null);
  const arm = usePageFocus(view, frame);
  useTabTitle(view);
  const openPage = (id: string): void => {
    if (id !== view) arm(id);
    open(id);
  };
  return { frame, openPage };
}

/** The access key, kept in the browser as it is set. */
function useRememberedKey(storage: TextStore, after: () => void): [string, (key: string) => void] {
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const set = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    after();
  };
  return [token, set];
}

/** The platform and league saved in this browser; `reload` takes up what is saved now. */
function useSavedLeague(storage: TextStore) {
  const [platform, setPlatform] = useState<Platform>(() => loadPlatform(storage));
  const [choice, setChoice] = useState<LeagueChoice | null>(() => loadChoice(storage));
  const reload = (): void => {
    setPlatform(loadPlatform(storage));
    setChoice(loadChoice(storage));
  };
  return { platform, setPlatform, choice, setChoice, reload };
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

/** The Sleeper username typed in the chooser, kept so a trip away to sign in loses nothing. */
function rememberedUser(storage: TextStore): {
  readonly savedUser: string | undefined;
  readonly onUserTyped: (user: string) => void;
} {
  return {
    savedUser: storage.getItem(TYPED_USER_KEY) ?? undefined,
    onUserTyped: (user) => {
      try {
        storage.setItem(TYPED_USER_KEY, user.slice(0, 40));
      } catch {
        // Nowhere to keep it: the person types it again after signing in.
      }
    },
  };
}

/** The league this browser last showed is saved, on the site it last used. */
function hasSavedLeague(storage: TextStore): boolean {
  if (loadPlatform(storage) === "espn") return storage.getItem(ESPN_CHOICE_KEY) !== null;
  return loadChoice(storage) !== null;
}

/** An ESPN league was chosen, or listed for this account, in this browser. */
function hasEspnLeague(storage: TextStore, token: string): boolean {
  return storage.getItem(ESPN_CHOICE_KEY) !== null || espnLeagueWasKnown(storage, token);
}

/** True once the server says this account has no ESPN league at all (and none was ever listed
 * or chosen here: then its last read has expired, and the tab says so): there is nothing for a tab to read, so the start page takes its place. */
function useNoEspnLeague(props: LeagueAppProps, token: string, platform: Platform): boolean {
  const { storage, fetch, serverUrl } = props;
  const ask = platform === "espn" && !hasEspnLeague(storage, token);
  const [none, setNone] = useState(false);
  useEffect(() => {
    if (!ask) {
      setNone(false);
      return undefined;
    }
    let live = true;
    void loadEspnLeagues(fetch, serverUrl, token).then((result) => {
      if (live) setNone(result.kind === "ok" && result.leagues.length === 0);
    });
    return () => {
      live = false;
    };
  }, [ask, fetch, serverUrl, token]);
  return ask && none;
}

/** An alert's link is read before the first draw (issue #1008): the page starts at the
 * linked league and tab, so nothing is read for the league used last and then again. The
 * address is kept until the address watcher hands it over once. */
function useStartLink(props: LeagueAppProps) {
  const [startLink] = useState(() => {
    const link = parseDeepLink(props.startHash ?? "");
    if (link !== null) rememberLinked(props.storage, link);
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

/** A tapped alert's link while the page is open: its league and tab. */
function useAlertLinks(
  props: LeagueAppProps,
  handedOver: (hash: string) => boolean,
  show: (tab: string) => void,
  changed: () => void,
): void {
  const { storage, links, tabHistory } = props;
  useEffect(() => {
    const opened = (hash: string): void => {
      const link = parseDeepLink(hash);
      if (link === null) return;
      if (handedOver(hash)) return void show(link.tab); // acted on before the first draw
      rememberLinked(storage, link);
      show(link.tab);
      changed();
    };
    return links?.(opened);
  }, [links, storage, tabHistory]);
}

export function LeagueApp(props: LeagueAppProps): JSX.Element {
  const [locked, setLocked] = useState<boolean | null>(null);
  const [token, useKey] = useRememberedKey(props.storage, () => setLocked(null));
  const start = useStartLink(props); // before the saved league is read, and through a sign-in
  if (useSignedOut(token, locked !== null, hasSavedLeague(props.storage))) {
    return <SignInPage page="league" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <LockContext.Provider value={setLocked}>
      <LeaguePage {...props} start={start} />
    </LockContext.Provider>
  );
}

function LeaguePage(
  props: LeagueAppProps & { readonly start: ReturnType<typeof useStartLink> },
): JSX.Element {
  const { storage, tabHistory, serverUrl, fetch } = props;
  const [token, useKey] = useRememberedKey(storage, () => changed());
  const { startLink, handedOver } = props.start;
  const { platform, setPlatform, choice, setChoice, reload } = useSavedLeague(storage);
  const [switching, setSwitching] = useState(false);
  const [starting, setStarting] = useState(platform === "sleeper" && choice === null);
  const { view, open, show } = useOpenTab(tabHistory, startLink?.tab ?? null);
  const { frame, openPage } = usePageBehaviour(view, open);
  const [epoch, setEpoch] = useState(0); // league changes and tapped alerts: tabs read again
  const changed = (): void => {
    reload(); // what is saved now: a different key may have cleared the league
    setSwitching(false);
    setStarting(false);
    setEpoch((n) => n + 1);
  };
  useAlertLinks(props, handedOver, show, changed);
  useLeagueName(props, token, choice, setChoice);

  const chooser = {
    serverUrl,
    storage,
    fetch,
    token,
    now: props.now,
    onKey: useKey,
    platform,
    choice,
    onPlatform: (next: Platform): void => {
      rememberPlatform(storage, next);
      // An ESPN league was chosen or listed here before: the tab shows it, or says that its
      // read expired.
      if (next === "espn" && hasEspnLeague(storage, token)) setStarting(false);
      setPlatform(next);
    },
    onSleeper: (next: LeagueChoice): void => {
      rememberSleeper(storage, next);
      changed();
    },
    ...rememberedUser(storage),
    onEspn: (leagueId: string): void => {
      rememberEspn(storage, leagueId);
      changed();
    },
  };
  // A league has to be chosen before any tab has anything to read: the start page takes the
  // tabs' place. It stays while the person moves between its two sites, until a league is
  // chosen.
  const noEspn = useNoEspnLeague(props, token, platform);
  const needsLeague = platform === "sleeper" ? choice === null : starting || noEspn;
  return (
    <KeyContext.Provider value={useKey}>
      <div class="ots-frame" ref={frame}>
        <PageHeader page="league" heading={null} />
        {!needsLeague && (
          <LeagueBar {...chooser} open={switching} onOpen={setSwitching} epoch={epoch}>
            <PageTitle id={view === MORE_ID ? MORE_TITLE_ID : undefined}>
              {tabLabel(view)}
            </PageTitle>
          </LeagueBar>
        )}
        {!needsLeague && <Tabs view={view} onPick={open} />}
        {needsLeague ? (
          <StartPage {...chooser} />
        ) : (
          <OpenPage
            key={epoch}
            {...props}
            platform={platform}
            token={token}
            onKey={useKey}
            view={view}
            onOpen={openPage}
          />
        )}
        <SiteFooter />
      </div>
    </KeyContext.Provider>
  );
}
