/**
 * The league page (/app/league/): the league bar (which league is read, "Switch
 * league"), the tab buttons, then the chosen tab's panel. The tabs themselves are listed
 * in tabs.ts. The open tab is kept in the browser's history (tab-history.ts).
 */
import { SignInPage, useSignedOut } from "../site/SignInGate";
import type { JSX } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Back } from "./Back";
import { parseDeepLink } from "./deep-link";
import { rememberEspn, rememberPlatform, rememberSleeper } from "../site/league-link";
import type { OpenedLeague } from "./AllLeagues";
import { GoneLeague } from "./GoneLeague";
import { useGoneWatch, type GoneWatch } from "./gone-watch";
import { followLink, type LinkStore } from "./linked";
import { countIsOld, hasSeveral, LEAGUES_ID, LEAGUES_LABEL, rememberCount } from "./league-count";
import { LeagueBar, type ChooserProps } from "./LeagueChooser";
import {
  ESPN_CHOICE_KEY,
  espnLeagueWasKnown,
  loadChoice,
  loadEspnLeagues,
  loadPlatform,
  loadUserLeagues,
  saveChoice,
  SLEEPER_CHOICE_KEY,
  TYPED_USER_KEY,
  type LeagueChoice,
  type Platform,
} from "./load";
import { KeyContext, LockContext } from "./NeedsKey";
import { StartPage } from "./StartPage";
import { OFF_SEASON } from "./off-season";
import { OpponentsGate } from "./OpponentsGate";
import { BOTH_LABEL, BothContext, bothOver, splitBoth } from "./both";
import { TabBar } from "./TabBar";
import { scrollWhenTall, toTabTop } from "./tab-scroll";
import type { TabProps } from "./types";
import { AllLeaguesPage, loadAllLeagues } from "./more-loader";
import { MORE_ID, MORE_TITLE_ID, MoreList } from "./MoreList";
import { FIRST_TAB, MAIN_TABS, TABS, isMoreTab } from "./tabs";
import type { LeagueAppProps } from "./types";
import { PageHeader } from "../site/PageHeader";
import { PageTitle } from "../site/PageTitle";
import { SiteFooter } from "../ui/SiteNav";

export type { LeagueAppProps } from "./types";
export { AdviceView, autoRefreshMs, trendWorth } from "./Waivers";

/** A page to open: a tab (with both lineups over it or not), the More list or all your
 * leagues. Anything else opens the first tab. */
function knownTab(id: string | null | undefined): string {
  if (typeof id === "string" && splitBoth(id).both) return id;
  return id === MORE_ID || id === LEAGUES_ID || TABS.some((tab) => tab.id === id)
    ? (id as string)
    : FIRST_TAB.id;
}

/** The open tab, kept in the browser's history: Back and Forward move between tabs. A fresh
 * visit opens on all leagues for someone in two or more. */
function useOpenTab(props: LeagueAppProps, linkedTab: string | null) {
  const { tabHistory, storage } = props;
  const [page, setPage] = useState<string>(() => {
    const fresh = hasSeveral(storage) ? LEAGUES_ID : FIRST_TAB.id;
    const start = linkedTab ?? tabHistory?.current() ?? fresh;
    // Kept in the entry, so Back comes back here and not to the first tab.
    if (start === LEAGUES_ID) tabHistory?.replace(start);
    return knownTab(start);
  });
  // The page the latest draw shows: Back onto the same one (the player view closing) must
  // not move the page.
  const drawn = useRef(page);
  drawn.current = page;
  const moving = useRef<(() => void) | null>(null);
  /** Ends the scroll still going on, then starts the next one. */
  const move = (start: () => (() => void) | null): void => {
    moving.current?.();
    moving.current = start();
  };
  useEffect(() => {
    const stop = tabHistory?.listen((tab, y) => {
      const next = knownTab(tab);
      if (next !== drawn.current) move(() => (y === undefined ? null : scrollWhenTall(y)));
      setPage(next);
    });
    return () => {
      move(() => null);
      stop?.();
    };
  }, [tabHistory]);
  const open = (id: string): void => {
    if (id === page) return;
    tabHistory?.push(id);
    setPage(id);
  };
  const show = (id: string): void => {
    tabHistory?.replace(id);
    setPage(id);
  };
  /** A tap on the tab row: with the row stuck, the new tab starts at its top. */
  const pick = (id: string, frame: HTMLElement | null): void => {
    if (id === page) return;
    open(id);
    move(() => toTabTop(frame));
  };
  const { tab: view, both: shown } = splitBoth(page);
  const both = {
    shown,
    open: () => open(bothOver(view)),
    close: () => open(view),
    gone: () => show(view),
  };
  return { view, open, show, pick, both };
}

/** The name of an open page: a tab's label, or "More" for the list. `first` is what the
 * first tab is called now: "This week" or "Off-season". */
function tabLabel(view: string, first = FIRST_TAB.label): string {
  if (view === LEAGUES_ID) return LEAGUES_LABEL;
  if (view === FIRST_TAB.id) return first;
  return view === MORE_ID ? "More" : (TABS.find((tab) => tab.id === view) ?? FIRST_TAB).label;
}

function ViewTitle(props: { readonly view: string; readonly first: string }): JSX.Element {
  const { view, first } = props;
  const both = useContext(BothContext)?.shown === true;
  return (
    <PageTitle id={view === MORE_ID ? MORE_TITLE_ID : undefined}>
      {both ? BOTH_LABEL : tabLabel(view, first)}
    </PageTitle>
  );
}

/** The page's title (the open tab's name) over the four tab buttons. */
function Tabs(props: {
  readonly view: string;
  readonly first: string;
  readonly onPick: (id: string) => void;
}): JSX.Element {
  const { view, first } = props;
  const tabs = MAIN_TABS.map((tab) => (tab === FIRST_TAB ? { ...tab, label: first } : tab));
  return <TabBar tabs={tabs} view={view} onPick={props.onPick} />;
}

/** The browser title follows the open page: "Lineup - Handcuff", "More - Handcuff". */
function useTabTitle(view: string, first: string): void {
  useEffect(() => {
    if (typeof document === "undefined") return;
    document.title = `${tabLabel(view, first)} - Handcuff`;
  }, [view, first]);
}

/** The heading a page opened from More (or by a jump) puts keyboard focus on. */
const PAGE_HEADING = ".otl-stick ~ h2, .otl-stick ~ * h2:not(.ots-problem-title)";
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
        (h) => h.closest("footer, [hidden]") === null,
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
function usePageBehaviour(view: string, open: (id: string) => void, league: string) {
  // The league (as opened) whose tabs said its season is over: it stays so on every page,
  // until another league is opened.
  const [offLeague, setOff] = useState<string | null>(null);
  const first = offLeague === league ? OFF_SEASON : FIRST_TAB.label;
  const frame = useRef<HTMLDivElement>(null);
  const arm = usePageFocus(view, frame);
  useTabTitle(view, first);
  const openPage = (id: string): void => {
    if (id !== view) arm(id);
    open(id);
  };
  /** The same page for another league, or the first tab in place of all leagues. */
  const readAgain = (id: string): void => {
    arm(id);
    open(id);
  };
  return { frame, openPage, readAgain, first, onOffSeason: () => setOff(league) };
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
  props: TabProps & {
    readonly view: string;
    readonly onOpen: (id: string) => void;
    readonly onReplace: (id: string) => void;
  },
): JSX.Element {
  const { view, onOpen, onReplace, ...shared } = props;
  if (view === MORE_ID) return <MoreList {...shared} onPick={onOpen} />;
  return (
    <>
      {isMoreTab(view) && <Back to="More" onBack={() => onOpen(MORE_ID)} />}
      <OpponentsGate
        {...shared}
        onOpenTab={onOpen}
        onReplaceTab={onReplace}
        tab={TABS.find((tab) => tab.id === view) ?? FIRST_TAB}
      />
    </>
  );
}

/** Whether the person is in two leagues or more. Counted quietly, once a week, a little
 * after the page has opened so its own answers come first. */
function useSeveral(props: LeagueAppProps, token: string): boolean {
  const { storage, fetch, serverUrl, now } = props;
  const [several, setSeveral] = useState(() => hasSeveral(storage));
  useEffect(() => {
    if (!countIsOld(storage, now())) return undefined;
    let live = true;
    const timer = setTimeout(() => {
      const username = loadChoice(storage)?.username ?? null;
      void loadAllLeagues()
        .then((module) => module.loadMyLeagues({ fetch, serverUrl, token }, username))
        .then((mine) => {
          if (!live) return;
          rememberCount(storage, mine, now());
          setSeveral(hasSeveral(storage));
        })
        .catch(() => undefined); // counted on another visit
    }, COUNT_AFTER_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [storage, fetch, serverUrl, token]);
  return several;
}

const COUNT_AFTER_MS = 4000;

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
    if (link !== null) followLink(props.storage, link);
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
      followLink(storage, link);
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

/** The page of all leagues. A tap on one, or one picked in the chooser there, makes it the
 * chosen league and opens its own This week. */
function EveryLeague(props: {
  readonly chooser: ChooserProps;
  readonly storage: TextStore;
}): JSX.Element {
  const { chooser, storage } = props;
  const onSleeper = (next: LeagueChoice): void => {
    rememberPlatform(storage, "sleeper");
    chooser.onSleeper(next);
  };
  const onEspn = (leagueId: string): void => {
    rememberPlatform(storage, "espn");
    chooser.onEspn(leagueId);
  };
  const openLeague = ({ platform, leagueId, name, username }: OpenedLeague): void => {
    if (platform === "espn") return void onEspn(leagueId);
    onSleeper({ leagueId, username: username ?? "", ...(name === "" ? {} : { name }) });
  };
  return (
    <AllLeaguesPage
      {...chooser}
      storage={storage}
      now={chooser.now ?? Date.now}
      chooser={{ ...chooser, onSleeper, onEspn }}
      onOpen={openLeague}
    />
  );
}

/** "This league isn't here any more", with the way back, in the open tab's place. The
 * person's tap, never the page, forgets a saved league. */
function Gone(props: {
  readonly gone: GoneWatch["gone"];
  readonly storage: LinkStore;
  /** Reads the saved league again. */
  readonly reload: () => void;
  /** The open page, for a league that is there. */
  readonly children: JSX.Element;
}): JSX.Element {
  const { storage, reload } = props;
  if (props.gone === null) return props.children;
  const { platform, back, redo } = props.gone;
  const leave = (): void => {
    if (back === null && redo === null) {
      const key = platform === "espn" ? ESPN_CHOICE_KEY : SLEEPER_CHOICE_KEY;
      if (storage.removeItem !== undefined) storage.removeItem(key);
      else storage.setItem(key, "");
    }
    reload();
  };
  const retry = (): void => {
    redo?.();
    reload();
  };
  return (
    <GoneLeague
      back={back?.name ?? null}
      espn={platform === "espn"}
      onBack={leave}
      onRetry={retry}
    />
  );
}

/** A league has to be chosen before any tab has anything to read: the start page takes the
 * tabs' place. It stays while the person moves between its two sites, until a league is
 * chosen. */
function useNeedsLeague(
  props: LeagueAppProps,
  token: string,
  platform: Platform,
  choice: LeagueChoice | null,
  starting: boolean,
): boolean {
  const noEspn = useNoEspnLeague(props, token, platform);
  return platform === "sleeper" ? choice === null : starting || noEspn;
}

/** One league: its bar with the page's title, the four tabs, and the open page. */
function TheLeague(props: {
  readonly chooser: ChooserProps;
  readonly both: ReturnType<typeof useOpenTab>["both"];
  readonly bar: {
    readonly open: boolean;
    readonly onOpen: (open: boolean) => void;
    readonly epoch: number;
  };
  readonly onAll: (() => void) | undefined;
  readonly view: string;
  readonly first: string;
  readonly onPick: (id: string) => void;
  readonly children: JSX.Element;
}): JSX.Element {
  const { view, first } = props;
  return (
    <BothContext.Provider value={props.both}>
      <LeagueBar {...props.chooser} {...props.bar} onAll={props.onAll}>
        <ViewTitle view={view} first={first} />
      </LeagueBar>
      <Tabs view={view} first={first} onPick={props.onPick} />
      {props.children}
    </BothContext.Provider>
  );
}

function LeaguePage(
  given: LeagueAppProps & { readonly start: ReturnType<typeof useStartLink> },
): JSX.Element {
  const { storage, serverUrl } = given;
  const watch = useGoneWatch(given.fetch, storage);
  const props = { ...given, fetch: watch.fetch };
  const [token, useKey] = useRememberedKey(storage, () => changed());
  const { startLink, handedOver } = props.start;
  const { platform, setPlatform, choice, setChoice, reload } = useSavedLeague(storage);
  const [switching, setSwitching] = useState(false);
  const [starting, setStarting] = useState(platform === "sleeper" && choice === null);
  const several = useSeveral(props, token);
  const { view, open, show, pick, both } = useOpenTab(props, startLink?.tab ?? null);
  const [epoch, setEpoch] = useState(0); // league changes and tapped alerts: tabs read again
  const page = usePageBehaviour(view, open, `${platform}|${epoch}`);
  const { frame, openPage, readAgain, first } = page;
  const changed = (): void => {
    reload(); // what is saved now: a different key may have cleared the league
    watch.reset(false);
    setSwitching(false);
    setStarting(false);
    setEpoch((n) => n + 1);
  };
  useAlertLinks(props, handedOver, show, changed);
  useLeagueName(props, token, choice, setChoice);

  /** Another league: the open page reads it, and focus follows; all leagues gives way. */
  const picked = (): void => {
    readAgain(view === LEAGUES_ID ? FIRST_TAB.id : view);
    changed();
    watch.reset(true);
  };
  const at = { platform, token, storage, onKey: useKey };
  const ways = { view, onOpen: openPage, onReplace: show, onOffSeason: page.onOffSeason };
  const chooser: ChooserProps = {
    ...at,
    serverUrl,
    fetch: watch.fetch,
    now: props.now,
    choice,
    onPlatform: (next: Platform): void => {
      watch.reset(true);
      rememberPlatform(storage, next);
      // An ESPN league was chosen or listed here before: the tab shows it, or says that its
      // read expired.
      if (next === "espn" && hasEspnLeague(storage, token)) setStarting(false);
      setPlatform(next);
    },
    onSleeper: (next: LeagueChoice): void => {
      rememberSleeper(storage, next);
      picked();
    },
    ...rememberedUser(storage),
    onEspn: (leagueId: string): void => {
      rememberEspn(storage, leagueId);
      picked();
    },
  };
  const needsLeague = useNeedsLeague(props, token, platform, choice, starting);
  return (
    <KeyContext.Provider value={useKey}>
      <div class="ots-frame" ref={frame}>
        <PageHeader page="league" heading={null} />
        {view === LEAGUES_ID ? (
          <EveryLeague chooser={chooser} storage={storage} />
        ) : needsLeague && watch.gone === null ? (
          <StartPage {...chooser} />
        ) : (
          <TheLeague
            {...{ chooser, both, view, first }}
            bar={{ open: switching, onOpen: setSwitching, epoch }}
            onAll={several ? () => openPage(LEAGUES_ID) : undefined}
            onPick={(id) => pick(id, frame.current)}
          >
            <Gone gone={watch.gone} storage={storage} reload={changed}>
              <OpenPage key={epoch} {...props} {...at} {...ways} />
            </Gone>
          </TheLeague>
        )}
        <SiteFooter />
      </div>
    </KeyContext.Provider>
  );
}
