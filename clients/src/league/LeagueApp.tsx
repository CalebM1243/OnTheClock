/**
 * The league page (/app/league/): the league bar (which league is read, "Switch
 * league"), the tab buttons, then the chosen tab's panel. The tabs themselves are listed
 * in tabs.ts. The open tab is kept in the browser's history (tab-history.ts).
 */
import { LeaguePictures } from "./team-pictures";
import { wishPlayer } from "../player/address";
import { PlayerOpener } from "../player/Tap";
import { openedPage } from "../site/lately-pages";
import { OnlyPages } from "./limit";
import { TeamOpener, useLeaveTeam } from "./TeamTap";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import type { JSX } from "preact";
import { useCallback, useContext, useEffect, useRef, useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Back } from "./Back";
import { parseDeepLink } from "./deep-link";
import { wishBoard } from "./board-wish";
import { wishFind } from "./find-wish";
import { wishGame } from "./game-wish";
import { wishPreview } from "./preview-wish";
import {
  rememberEspn,
  rememberPlatform,
  nameYahoo,
  rememberYahoo,
  rememberSleeper,
} from "../site/league-link";
import type { OpenedLeague } from "./AllLeagues";
import { useAccountLeague } from "./account-league";
import { GoneLeague } from "./GoneLeague";
import { useGoneWatch, type GoneWatch } from "./gone-watch";
import { followLink, type LinkStore } from "./linked";
import {
  countAgain,
  countIsOld,
  hasSeveral,
  LEAGUES_ID,
  LEAGUES_LABEL,
  isAllLeagues,
  PLAYERS_ID,
  PLAYERS_LABEL,
  myUsername,
  rememberCount,
  sawList,
} from "./league-count";
import { LeagueBar } from "./LeagueBar";
import type { ChooserProps } from "./LeagueChooser";
import { usePageFocus } from "./page-focus";
import { ReadyLine } from "./ready-line";
import {
  ESPN_CHOICE_KEY,
  espnLeagueWasKnown,
  chosenLeague,
  YAHOO_CHOICE_KEY,
  loadPlatform,
  loadUserLeagues,
  saveChoice,
  SLEEPER_CHOICE_KEY,
  TYPED_USER_KEY,
  type LeagueChoice,
  type Platform,
} from "./load";
import { loadListedEspn } from "./espn-listed";
import { Loading } from "./Loading";
import { FRONT_PEEK_KEY } from "../site/saved-league";
import { KeyContext, LockContext } from "./NeedsKey";
import { OFF_SEASON } from "./off-season";
import { OpponentsGate } from "./OpponentsGate";
import { useOverSeason } from "./over-leagues";
import { useAskSeason } from "./season-ask";
import { OtherDraft } from "./other-draft-gate";
import type { Props as OtherDraftProps } from "./OtherDraft";
import { BOTH_LABEL, BothContext, bothOver, splitBoth } from "./both";
import { TabBar } from "./TabBar";
import { useThumb } from "./thumb";
import { scrollWhenTall, toTabTop } from "./tab-scroll";
import type { TabProps } from "./types";
import { AllLeaguesPage, forgetAllLeagues, loadAllLeagues, StartPageLater } from "./more-loader";
import { keepFirstYear } from "./more-facts";
import { LookLater } from "./LookLater";
import { meta } from "./more-meta";
import { MORE_ID, MORE_TITLE_ID, MoreList, useLeagueLabels, usePageIds } from "./MoreList";
import { YahooLeftOut } from "./YahooLeague";
import { YahooSource } from "./YahooSource";
import { useTabRow } from "./after-tabs";
import { FIRST_TAB, TABS, UNDER, isMoreTab } from "./tabs";
import type { LeagueAppProps, LeagueTab } from "./types";
import { PageHeader } from "../site/PageHeader";
import { pageTitle } from "../site/name";
import { PageTitle } from "../site/PageTitle";
import { Guard } from "../site/Guard";
import { SiteFooter } from "../ui/SiteNav";

export type { LeagueAppProps } from "./types";

/** The Season recap, which leads to other pages under More. */
const RECAP_ID = meta("recap").id;

/** A page to open: a tab (with both lineups over it or not), the More list or all your
 * leagues. Anything else opens the first tab. */
function knownTab(id: string | null | undefined): string {
  if (typeof id === "string" && splitBoth(id).both) return id;
  return id === MORE_ID || isAllLeagues(id) || TABS.some((tab) => tab.id === id)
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
      if (next !== drawn.current) move(() => scrollWhenTall(y ?? 0));
      setPage(next);
    });
    return () => {
      move(() => null);
      stop?.();
    };
  }, [tabHistory]);
  // The page opened from the Season recap: its way back leads there (issue #3178).
  const [ofRecap, setOfRecap] = useState<string | null>(null);
  const leave = (id: string): void => {
    if (id === page) return;
    if (page === RECAP_ID) setOfRecap(id);
    else if (id === ofRecap) setOfRecap(null);
    setPage(id);
  };
  const open = (id: string): void => {
    if (id !== page) tabHistory?.push(id);
    leave(id);
  };
  const show = (id: string): void => {
    tabHistory?.replace(id);
    leave(id);
  };
  /** A tap on the tab row: with the row stuck, the new tab starts at its top. */
  const pick = (id: string, frame: HTMLElement | null): void => {
    if (id === page) return;
    open(id);
    move(() => toTabTop(frame));
  };
  const { tab: view, both: shown } = splitBoth(page);
  const [team, pickTeam] = useState<string | null>(null);
  const both = {
    shown,
    team,
    pick: pickTeam,
    open: (other?: string) => {
      pickTeam(other ?? null);
      open(bothOver(view));
    },
    close: () => open(view),
    gone: () => show(view),
  };
  /** Leaves the page where it is: what was asked for scrolls itself into view. */
  const stay = (): void => move(() => null);
  return { view, open, show, pick, both, stay, fromRecap: view === ofRecap };
}

/** What the first tab is called until the league has drafted (the draft has its own page). */
const YOUR_DRAFT = "Your league";

/** The name of an open page: a tab's label, or "More" for the list. `first` is what the
 * first tab is called now: "Your league", "This week" or "Off-season". */
function tabLabel(view: string, first = FIRST_TAB.label): string {
  if (view === LEAGUES_ID) return LEAGUES_LABEL;
  if (view === PLAYERS_ID) return PLAYERS_LABEL;
  if (view === FIRST_TAB.id) return first;
  return view === MORE_ID ? "More" : (TABS.find((tab) => tab.id === view) ?? FIRST_TAB).label;
}

/** "‹ More" over a page under More; "‹ Waivers" over one opened from a tab, "‹ Season recap"
 * over one opened from there. */
function WayBack(props: {
  readonly view: string;
  readonly row: readonly string[];
  readonly fromRecap: boolean;
  readonly onOpen: (id: string) => void;
}): JSX.Element | null {
  const { view, row, onOpen } = props;
  if (!isMoreTab(view) || row.includes(view)) return null;
  const above = row.includes(UNDER[view] ?? "") ? UNDER[view] : undefined;
  const under = props.fromRecap ? RECAP_ID : above;
  return (
    <Back
      to={under === undefined ? "More" : tabLabel(under)}
      title={tabLabel(view)}
      onBack={() => onOpen(under ?? MORE_ID)}
    />
  );
}

function ViewTitle(props: { readonly view: string; readonly first: string }): JSX.Element {
  const { view, first } = props;
  const both = useContext(BothContext)?.shown === true;
  return (
    <PageTitle
      id={view === MORE_ID ? MORE_TITLE_ID : undefined}
      help={view === MORE_ID || both ? undefined : `league/${view}`}
    >
      {both ? BOTH_LABEL : tabLabel(view, first)}
    </PageTitle>
  );
}

/** The tab buttons, the first one by its name of now. */
function Tabs(props: {
  readonly view: string;
  readonly first: string;
  readonly row: readonly LeagueTab[];
  readonly onPick: (id: string) => void;
}): JSX.Element {
  const { view, first } = props;
  const tabs = props.row.map((tab) => (tab === FIRST_TAB ? { ...tab, label: first } : tab));
  return <TabBar tabs={tabs} view={view} onPick={props.onPick} />;
}

/** The browser title follows the open page: "Lineup · League · Handcuff", "More · League · Handcuff". */
function useTabTitle(view: string, first: string): void {
  useEffect(() => {
    if (typeof document === "undefined") return;
    document.title = pageTitle(tabLabel(view, first), "League");
  }, [view, first]);
  useEffect(() => openedPage(`/app/league/#${view}`), [view]);
}

/** The page's title and focus: the frame to put a ref on, and how a page opens from inside
 * the page (More, "‹ More", a jump), which takes focus; the tab buttons keep it. */
function usePageBehaviour(
  view: string,
  open: (id: string) => void,
  league: string,
  at: TabProps,
  thumb: {
    readonly both: { readonly shown: boolean };
    readonly pick: (id: string, frame: HTMLElement | null) => void;
    readonly setEpoch: (next: (n: number) => number) => void;
  },
) {
  // The same for a league that hasn't drafted, until its tabs say that it has.
  const [draftLeague, setDraft] = useState<string | null>(null);
  const season = useOverSeason(at, league);
  const first = draftLeague === league ? YOUR_DRAFT : season.over ? OFF_SEASON : FIRST_TAB.label;
  const { pages, seasons } = usePageIds({ ...at, firstTab: first });
  const tabs = useTabRow(at, league, first === OFF_SEASON, pages, seasons);
  const tabRow = tabs.map((tab) => tab.id);
  const frame = useRef<HTMLDivElement>(null);
  const arm = usePageFocus(view, frame);
  useThumb(frame, view, tabRow, thumb.both.shown, thumb.pick, () => thumb.setEpoch((n) => n + 1));
  useTabTitle(view, first);
  const beforeDraft = (waiting: boolean): void => setDraft(waiting ? league : null);
  useAskSeason(at, view, frame, { over: season.say, waiting: beforeDraft });
  const openPage = (id: string): void => {
    if (id !== view) arm(id);
    open(id);
  };
  /** The same page for another league, or the first tab in place of all leagues. */
  const readAgain = (id: string): void => {
    arm(id);
    open(id);
  };
  const says = {
    firstTab: first,
    tabRow,
    onOffSeason: () => season.say(true),
    onSeasonRead: season.say,
    onBeforeDraft: beforeDraft,
  };
  return { frame, openPage, readAgain, first, tabs, tabRow, says };
}

/** Switching the site in the chooser keeps focus on that site's button; when the chooser
 * goes away with the switch (the first choice), on "Switch league", never the body. */
function useKeepPlatformFocus(
  platform: Platform,
  frame: { readonly current: HTMLElement | null },
): { current: Platform | null } {
  const wanted = useRef<Platform | null>(null);
  useEffect(() => {
    const name = wanted.current;
    wanted.current = null;
    const root = frame.current;
    if (name === null || root === null) return;
    const button =
      root.querySelector<HTMLElement>(`[data-platform="${name}"]`) ??
      root.querySelector<HTMLElement>("[data-switch-league]");
    button?.focus({ preventScroll: true });
  }, [platform]);
  return wanted;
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
  const [choice, setChoice] = useState<LeagueChoice | null>(() =>
    chosenLeague(storage, loadPlatform(storage)),
  );
  const pickPlatform = (next: Platform): void => {
    setPlatform(next);
    setChoice(chosenLeague(storage, next));
  };
  const reload = (): void => pickPlatform(loadPlatform(storage));
  /** What Yahoo calls its league: kept in this browser, for one known only by number. */
  const named = (name: string): void => {
    if (choice === null || choice.name === name) return;
    nameYahoo(storage, choice.leagueId, name);
    setChoice({ ...choice, name });
  };
  return { platform, pickPlatform, choice, setChoice, named, reload };
}

/** A league saved before names were kept gets its name from the user's list, quietly. */
function useLeagueName(
  props: LeagueAppProps,
  token: string,
  choice: LeagueChoice | null,
  onNamed: (choice: LeagueChoice) => void,
  platform: Platform,
): void {
  const { storage, fetch, serverUrl } = props;
  useEffect(() => {
    // A Yahoo league is named by its own read (the footer's).
    if (platform === "yahoo") return undefined;
    if (choice === null || choice.name !== undefined) return undefined;
    let live = true;
    void loadUserLeagues(fetch, serverUrl, token, choice.username).then((result) => {
      if (!live || result.kind !== "ok") return;
      const name = result.leagues.find((l) => l.leagueId === choice.leagueId)?.name;
      // A link just followed may have saved another league, which this effect has not been
      // told of yet (it is cleaned up only after the next draw).
      const saved = chosenLeague(storage, platform)?.leagueId;
      if (name === undefined || name === "" || saved !== choice.leagueId) return;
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
    readonly fromRecap: boolean;
    readonly onOpen: (id: string) => void;
    readonly onReplace: (id: string) => void;
  },
): JSX.Element {
  const { view, fromRecap, onOpen, onReplace, ...shared } = props;
  const team = useLeaveTeam(onOpen);
  // A tab that breaks leaves the title and the tab buttons working; another tab starts afresh.
  const from = `league-${view}`;
  if (view === MORE_ID) {
    return (
      <Guard key={view} from={from} what={tabLabel(view)}>
        <MoreList {...shared} onPick={onOpen} />
      </Guard>
    );
  }
  const page = (
    <>
      <WayBack view={view} row={props.tabRow ?? []} fromRecap={fromRecap} onOpen={onOpen} />
      <TeamOpener {...shared} view={view} onOpenTab={onOpen} leave={team.leave}>
        <Guard key={view} from={from} what={tabLabel(view)}>
          <OpponentsGate
            {...shared}
            onOpenTab={onOpen}
            onReplaceTab={onReplace}
            tab={TABS.find((tab) => tab.id === view) ?? FIRST_TAB}
          />
        </Guard>
      </TeamOpener>
    </>
  );
  return (
    <PlayerOpener {...shared} view={view} onOpenTab={team.open}>
      {page}
    </PlayerOpener>
  );
}

/** Whether the person is in two leagues or more. Counted quietly once a league is
 * connected, a little after the page has opened so its own answers come first: at most once
 * a visit. A list that came back for the chooser raises it without asking. */
function useSeveral(
  props: LeagueAppProps,
  token: string,
  choosing: boolean,
  view: string,
  openPage: (id: string) => void,
): { readonly several: boolean; readonly onListed: (site: Platform, playing: number) => boolean } {
  const { storage, fetch, serverUrl, now } = props;
  const [, redraw] = useState(0);
  const counted = useRef(false);
  // The sample league (limit.ts) is the only league there is: nothing to count.
  const sample = useContext(OnlyPages) !== null;
  const connected = !choosing && !sample;
  useEffect(() => {
    if (!connected || counted.current || !countIsOld(storage, now())) return undefined;
    let live = true;
    const timer = setTimeout(() => {
      void loadAllLeagues()
        .then(async (code) => {
          const yahoo = code.yahooAsk(storage);
          const who = myUsername(storage);
          const mine = await code.loadMyLeagues({ fetch, serverUrl, token }, who, yahoo);
          if (!live) return; // asked again: the key or the league changed
          counted.current = true;
          rememberCount(storage, mine, now());
          code.keepDrafts(storage, mine, now());
          keepFirstYear({ storage, token, platform: loadPlatform(storage), now }, mine.leagues);
          redraw((n) => n + 1);
        })
        .catch(() => undefined); // Its code didn't arrive: counted on a later visit.
    }, COUNT_AFTER_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [connected, storage, fetch, serverUrl, token]);
  const saw = (site: Platform, playing: number): boolean => {
    sawList(storage, site, playing, now());
    redraw((n) => n + 1);
    return hasSeveral(storage);
  };
  const onListed = useFirstFound(saw, choosing && !isAllLeagues(view), () => openPage(LEAGUES_ID));
  return { several: hasSeveral(storage), onListed };
}

/** The first connection: with no league chosen yet and two or more found, all of them open
 * in place of a list to pick from. Once a visit, so Back gets to the pick list. */
function useFirstFound(
  saw: (site: Platform, playing: number) => boolean,
  choosing: boolean,
  openAll: () => void,
): (site: Platform, playing: number) => boolean {
  const done = useRef(false);
  // A list can come back after later draws: it is judged by the latest one.
  const latest = useRef({ saw, choosing, openAll });
  latest.current = { saw, choosing, openAll };
  return useCallback((site, playing) => {
    const at = latest.current;
    if (!at.saw(site, playing) || !at.choosing || done.current) return false;
    done.current = true;
    at.openAll();
    return true;
  }, []);
}

const COUNT_AFTER_MS = 4000;

/** The Sleeper username typed in the chooser, kept so a trip away to sign in loses nothing. */
function rememberedUser(storage: TextStore): {
  readonly savedUser: string | undefined;
  readonly userShown: boolean;
  readonly onUserTyped: (user: string) => void;
} {
  // Typed here before, or found on the front page before signing in (front/Peek.tsx).
  const shown = storage.getItem(FRONT_PEEK_KEY);
  const savedUser = storage.getItem(TYPED_USER_KEY) ?? shown ?? undefined;
  return {
    savedUser,
    userShown: shown !== null && savedUser === shown,
    onUserTyped: (user) => {
      try {
        storage.setItem(TYPED_USER_KEY, user.slice(0, 40));
      } catch {
        // Nowhere to keep it: the person types it again after signing in.
      }
    },
  };
}

/** The ways to the page of all leagues. The line above the tabs is there only where it was
 * known when the page opened, or once that page has been open: found out later, it would
 * push the tabs down under a finger (#1689). "Switch league" has the way at once. */
function useWaysToAll(several: boolean, view: string, openPage: (id: string) => void) {
  const line = useRef(several);
  if (view === LEAGUES_ID) line.current = several;
  const onAll = several ? () => openPage(LEAGUES_ID) : undefined;
  return { onAll, onBack: line.current ? onAll : undefined };
}

/** The league this browser last showed is saved, on the site it last used. */
export function hasSavedLeague(storage: TextStore): boolean {
  if (loadPlatform(storage) === "espn") return storage.getItem(ESPN_CHOICE_KEY) !== null;
  return chosenLeague(storage, loadPlatform(storage)) !== null;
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
    void loadListedEspn(fetch, serverUrl, token, { quick: true }).then((result) => {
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
    if (link?.find !== undefined) wishFind(link.find);
    if (link?.player !== undefined) wishPlayer(link.player);
    if (link?.board === true) wishBoard();
    if (link?.game !== undefined) wishGame(link.game);
    if (link?.preview === true) wishPreview();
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
  /** Ends the tab's scroll to its top: a looked-up player's card scrolls itself. */
  stay: () => void,
): void {
  const { storage, links, tabHistory } = props;
  useEffect(() => {
    const opened = (hash: string): void => {
      const link = parseDeepLink(hash);
      if (link === null) return;
      if (handedOver(hash)) return void show(link.tab); // acted on before the first draw
      // "Your leagues" asked for by an alert: what was read a while ago isn't shown again.
      if (link.tab === LEAGUES_ID) forgetAllLeagues();
      followLink(storage, link);
      if (link.board === true) wishBoard();
      show(link.tab);
      changed();
      if (link.game !== undefined) wishGame(link.game);
      if (link.player !== undefined) wishPlayer(link.player);
      if (link.preview === true) wishPreview();
      if (link.find !== undefined) {
        stay();
        wishFind(link.find);
      }
    };
    return links?.(opened);
  }, [links, storage, tabHistory]);
}

export function LeagueApp(props: LeagueAppProps): JSX.Element {
  const [locked, setLocked] = useState<boolean | null>(null);
  const [token, useKey] = useRememberedKey(props.storage, () => setLocked(null));
  const start = useStartLink(props); // before the saved league is read, and through a sign-in
  if (useSignedOut(token, locked !== null, hasSavedLeague(props.storage))) {
    const look = <LookLater />;
    return <SignInPage page="league" wrongKey={locked === true} onKey={useKey} look={look} />;
  }
  return (
    <LockContext.Provider value={setLocked}>
      <LeaguePage {...props} start={start} />
    </LockContext.Provider>
  );
}

/** In the tabs' place until a league is chosen: a wait for the account's own, then the start
 * page. */
function NoLeagueYet(props: {
  readonly waiting: boolean;
  readonly chooser: ChooserProps;
}): JSX.Element {
  if (props.waiting) return <Loading shape="tab">Looking for your league…</Loading>;
  return <StartPageLater {...props.chooser} />;
}

/** The page of all leagues. A tap on one, or one picked in the chooser there, makes it the
 * chosen league and opens its own This week. */
function EveryLeague(props: {
  readonly chooser: ChooserProps;
  readonly storage: TextStore;
  /** A Yahoo league is listed: the footer names Yahoo as the source. */
  readonly setListed: (leagueId: string | null) => void;
  readonly view: string;
  readonly openPage: (id: string) => void;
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
  const onYahoo: ChooserProps["onYahoo"] = (next) => {
    rememberPlatform(storage, "yahoo");
    chooser.onYahoo(next);
  };
  const openLeague = ({ platform, leagueId, name, username }: OpenedLeague): void => {
    if (platform === "espn") return void onEspn(leagueId);
    if (platform === "yahoo") return void onYahoo({ leagueId, name });
    onSleeper({ leagueId, username: username ?? "", ...(name === "" ? {} : { name }) });
  };
  return (
    <AllLeaguesPage
      {...chooser}
      storage={storage}
      now={chooser.now ?? Date.now}
      chooser={{ ...chooser, onSleeper, onEspn, onYahoo }}
      onOpen={openLeague}
      onFromYahoo={props.setListed}
      players={props.view === PLAYERS_ID}
      onPlayers={(open) => props.openPage(open ? PLAYERS_ID : LEAGUES_ID)}
    />
  );
}

/** Over the page: its header, then another league's draft if one is near. */
function Top(
  props: Omit<OtherDraftProps, "onAll"> & {
    readonly needsLeague: boolean;
    readonly openPage: (view: string) => void;
  },
): JSX.Element {
  return (
    <>
      <PageHeader page="league" heading={null} />
      {!props.needsLeague && <OtherDraft {...props} onAll={() => props.openPage(LEAGUES_ID)} />}
    </>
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
      const key =
        platform === "espn"
          ? ESPN_CHOICE_KEY
          : platform === "yahoo"
            ? YAHOO_CHOICE_KEY
            : SLEEPER_CHOICE_KEY;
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
  return platform === "espn" ? starting || noEspn : choice === null;
}

/** One league: its bar with the page's title, the four tabs, and the open page. */
function TheLeague(props: {
  readonly chooser: ChooserProps;
  readonly both: ReturnType<typeof useOpenTab>["both"];
  readonly bar: {
    readonly open: boolean;
    readonly onOpen: (open: boolean) => void;
    readonly epoch: number;
    readonly tabHistory: LeagueAppProps["tabHistory"];
  };
  readonly toAll: ReturnType<typeof useWaysToAll>;
  readonly view: string;
  readonly first: string;
  readonly tabs: readonly LeagueTab[];
  readonly onPick: (id: string) => void;
  readonly children: JSX.Element;
}): JSX.Element {
  const { view, first } = props;
  return (
    <BothContext.Provider value={props.both}>
      <LeagueBar {...props.chooser} {...props.bar} {...props.toAll}>
        <ViewTitle view={view} first={first} />
      </LeagueBar>
      <Tabs view={view} first={first} row={props.tabs} onPick={props.onPick} />
      {props.children}
    </BothContext.Provider>
  );
}

/** Another site was chosen: its league, if one is known, or its start page. */
function switchSite(
  on: {
    readonly storage: TextStore;
    readonly token: string;
    readonly platform: Platform;
    readonly setStarting: (starting: boolean) => void;
    readonly focus: ReturnType<typeof useKeepPlatformFocus>;
    readonly pickPlatform: (next: Platform) => void;
  },
  then: { readonly reset: () => void; readonly picked: () => void },
): ChooserProps["onPlatform"] {
  return (next, tapped = false) => {
    then.reset();
    rememberPlatform(on.storage, next);
    // An ESPN league was chosen or listed here before: the tab shows it, or says that its
    // read expired.
    if (next === "espn" && hasEspnLeague(on.storage, on.token)) on.setStarting(false);
    on.focus.current = tapped && next !== on.platform ? next : null;
    on.pickPlatform(next);
    if (tapped) then.picked();
  };
}

/** A Yahoo league's tabs: under them, what our numbers leave out of it. */
function WithYahoo(
  props: Omit<Parameters<typeof YahooLeftOut>[0], "leagueId"> & {
    readonly leagueId: string | null;
    readonly children: JSX.Element;
  },
): JSX.Element {
  const { leagueId } = props;
  return (
    <>
      {props.children}
      {leagueId !== null && <YahooLeftOut key={leagueId} {...props} leagueId={leagueId} />}
    </>
  );
}

/** What a pick in the chooser saves. `byHand` is called first, unless the page chose by
 * itself. */
function whatPicksDo(
  storage: TextStore,
  byHand: () => void,
  picked: () => void,
): Pick<ChooserProps, "onSleeper" | "onEspn" | "onYahoo"> {
  return {
    onSleeper: (next) => {
      rememberSleeper(storage, next);
      countAgain(storage);
      byHand();
      picked();
    },
    onEspn: (leagueId, byItself) => {
      rememberEspn(storage, leagueId);
      countAgain(storage);
      if (byItself !== true) byHand();
      picked();
    },
    onYahoo: (next) => {
      rememberYahoo(storage, next);
      countAgain(storage);
      byHand();
      picked();
    },
  };
}

type FootProps = Omit<Parameters<typeof useLeagueLabels>[0], "firstTab"> & {
  /** What the first tab is called now. */
  readonly first: string;
  readonly view: string;
  /** The Yahoo league on screen, and on the page of all leagues one listed there. */
  readonly yahooId: string | null;
  readonly listed: string | null;
  readonly openPage: (id: string) => void;
  /** No league is chosen yet, so "See also" names none of its pages. */
  readonly needsLeague: boolean;
};

function Foot(props: FootProps): JSX.Element {
  const { view, openPage } = props;
  const all = isAllLeagues(view);
  const yahooId = all ? props.listed : props.yahooId;
  const lead = yahooId !== null && <YahooSource leagueId={yahooId} />;
  const label = useLeagueLabels({ ...props, firstTab: props.first }, props.first === YOUR_DRAFT);
  const league =
    all || props.needsLeague
      ? undefined
      : { label, open: openPage, over: props.first === OFF_SEASON };
  return <SiteFooter from={`league-${view}`} lead={lead} league={league} />;
}

/** The Yahoo league on screen, and on the page of all leagues one listed there: the footer
 * credits Yahoo for either. */
function useYahooShown(platform: Platform, choice: LeagueChoice | null) {
  const [listed, setListed] = useState<string | null>(null);
  const yahooId = platform === "yahoo" ? (choice?.leagueId ?? null) : null;
  return { yahooId, listed, setListed };
}

/** What the chooser and the start page are given. */
function chooserOf(
  at: Omit<TabProps, "now">,
  on: {
    readonly onListed: NonNullable<ChooserProps["onListed"]>;
    readonly now: NonNullable<ChooserProps["now"]>;
    readonly choice: LeagueChoice | null;
    readonly platform: Platform;
    readonly platformFocus: ReturnType<typeof useKeepPlatformFocus>;
    readonly pickPlatform: (next: Platform) => void;
    readonly setStarting: (starting: boolean) => void;
    readonly watch: ReturnType<typeof useGoneWatch>;
    readonly account: ReturnType<typeof useAccountLeague>;
    readonly picked: () => void;
  },
): ChooserProps {
  const { token, storage } = at;
  const { platform, setStarting, pickPlatform, watch, account, picked } = on;
  return {
    ...at,
    onListed: on.onListed,
    now: on.now,
    choice: on.choice,
    onPlatform: switchSite(
      { storage, token, platform, setStarting, focus: on.platformFocus, pickPlatform },
      { reset: () => watch.reset(true), picked: account.picked },
    ),
    ...whatPicksDo(storage, account.picked, picked),
    ...rememberedUser(storage),
  };
}

function LeaguePage(
  given: LeagueAppProps & { readonly start: ReturnType<typeof useStartLink> },
): JSX.Element {
  const { storage, serverUrl, now } = given;
  const watch = useGoneWatch(given.fetch, storage);
  const props = { ...given, fetch: watch.fetch };
  const [token, useKey] = useRememberedKey(storage, () => changed());
  const { platform, pickPlatform, choice, setChoice, named, reload } = useSavedLeague(storage);
  const [switching, setSwitching] = useState(false);
  const [starting, setStarting] = useState(platform !== "espn" && choice === null);
  const { view, open, show, pick, both, stay, fromRecap } = useOpenTab(
    props,
    props.start.startLink?.tab ?? null,
  );
  const [epoch, setEpoch] = useState(0); // league changes and tapped alerts: tabs read again
  const at = { platform, token, storage, serverUrl, fetch: watch.fetch, onKey: useKey, now };
  const page = usePageBehaviour(view, open, `${platform}|${epoch}`, at, { both, pick, setEpoch });
  const { frame, openPage, readAgain, first } = page;
  const changed = (): void => {
    reload(); // what is saved now: a different key may have cleared the league
    watch.reset(false);
    setSwitching(false);
    setStarting(false);
    setEpoch((n) => n + 1);
  };
  useAlertLinks(props, props.start.handedOver, show, changed, stay);
  const account = useAccountLeague(props, token, changed);
  useLeagueName(props, token, choice, setChoice, platform);

  /** Another league: the open page reads it, and focus follows; all leagues gives way. */
  const picked = (): void => {
    readAgain(isAllLeagues(view) ? FIRST_TAB.id : view);
    changed();
    watch.reset(true);
  };
  const needsLeague = useNeedsLeague(props, token, platform, choice, starting);
  const { several, onListed } = useSeveral(props, token, needsLeague, view, openPage);
  const toAll = useWaysToAll(several, view, openPage);
  const platformFocus = useKeepPlatformFocus(platform, frame);
  const moves = { onOpen: openPage, onReplace: show, onLeagueChanged: picked };
  const ways = { view, fromRecap, ...moves, ...page.says };
  const chooser = chooserOf(at, {
    ...{ onListed, now, choice, platform, platformFocus, pickPlatform },
    ...{ setStarting, watch, account, picked },
  });
  const yahoo = useYahooShown(platform, choice);
  const pictured = { token, platform, epoch, leagueId: choice?.leagueId ?? null };
  return (
    <KeyContext.Provider value={useKey}>
      <LeaguePictures {...props} {...pictured}>
        <div class="ots-frame" ref={frame} data-view={view}>
          <ReadyLine view={view} name={tabLabel(view, first)} frame={frame} />
          <Top {...props} {...{ token, view, platform, choice, needsLeague, openPage }} />
          {isAllLeagues(view) ? (
            <EveryLeague
              key={epoch}
              {...{ chooser, storage, view, openPage, setListed: yahoo.setListed }}
            />
          ) : needsLeague && watch.gone === null ? (
            <NoLeagueYet waiting={account.waiting} chooser={chooser} />
          ) : (
            <TheLeague
              {...{ chooser, both, view, first, toAll, tabs: page.tabs }}
              bar={{ open: switching, onOpen: setSwitching, epoch, tabHistory: props.tabHistory }}
              onPick={(id) => pick(id, frame.current)}
            >
              <WithYahoo {...at} leagueId={yahoo.yahooId} onName={named}>
                <Gone gone={watch.gone} storage={storage} reload={changed}>
                  <OpenPage key={epoch} {...props} {...at} {...ways} />
                </Gone>
              </WithYahoo>
            </TheLeague>
          )}
          <Foot {...at} {...page} {...yahoo} {...{ view, needsLeague }} />
        </div>
      </LeaguePictures>
    </KeyContext.Provider>
  );
}
