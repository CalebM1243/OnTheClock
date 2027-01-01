/**
 * The prep board page (`/app/board/`): every player in value tiers for a format, the
 * players the room drafts much earlier or later than our value, whose ADP is moving,
 * and the person's own tags and notes (which the live panel shows as badges).
 *
 * The format comes from "Your league" (the setup every prep page shares): no league
 * link or name is asked for or sent.
 */
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { Problem } from "../site/Problem";
import type { ComponentChildren, ComponentProps, Context, JSX } from "preact";
import { useCallback, useEffect, useMemo, useRef, useState } from "preact/hooks";

import { CallsLine, CallsOverLine } from "../calls/CallsLine";
import { countCalls } from "../calls/calls";
import { CallsMade } from "../calls/later";
import { dropEarlier } from "../calls/load";
import { rememberBoardPath } from "../core/early";
import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { sourceName } from "../core/words";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { boardPath, loadBoard, type BoardFetch, type Format, type Result } from "./load";
import { rookieBoard, listIsNewer } from "./model";
import { useNotes, type NotesState } from "./use-notes";
import { useView, type View } from "./use-view";
import { DraftLengthContext, DraftSpotContext, type DraftSpot } from "./DraftOrder";
import { spotPicks } from "../core/pick-order";
import { StarContext, TagsContext } from "../ui/tags";
import { KindStore } from "./ChartChoice";
import { PasteHost } from "./paste-host";
import { NotesLater } from "./notes-later";
import { useWide } from "../rankings/columns";
import { SinceCardLater, useCard } from "./since-later";
import { newsOf, SinceContext, useOnTop, useSince } from "./use-since";
import { PlanLater } from "./plan-later";
import { PlanAdding } from "./plan-add-later";
import {
  AuctionContext,
  CompareHost,
  GapsView,
  KeptContext,
  MoversView,
  noMovesWords,
  RookiesContext,
  TiersView,
  type Auction,
  type NoteActions,
} from "./views";
import { usePrices } from "../site/use-prices";
import { KEEPERS_UNSET } from "../league/keeping";
import type { Kept } from "./keeping-read";
import { PicksCredit } from "../site/PicksCredit";
import { PageHeader } from "../site/PageHeader";
import { Loading } from "../league/Loading";
import { KeyForm } from "../site/KeyForm";
import { DraftsOnly } from "../site/DraftsOnly";
import { LeagueBar } from "../site/LeagueBar";
import {
  boardFormat,
  hasSavedLeague,
  lineupOf,
  sheetSettings,
  type LeagueSetup,
} from "../site/league-setup";
import { sourceIsDynasty } from "../site/league-kind";
import { loadSetupWithLeague } from "../site/league-link";
import { PlayerOpener } from "../player/Tap";
import { PickSource } from "./AveragePickLine";
import { SiteFooter } from "../ui/SiteNav";
import { HOST_DRAFT } from "../site/links-to";

export interface BoardAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: BoardFetch;
  /** Waits this long (ms); tests pass a quick one. */
  readonly wait?: (ms: number) => Promise<void>;
}

/** The page's views, in the order of their buttons. One word or two each, so all four are in
sight on a phone; each view's own headings say the rest. */
export const VIEWS: readonly { readonly id: View; readonly label: string }[] = [
  { id: "tiers", label: "Tiers" },
  { id: "gaps", label: "Bargains" },
  { id: "movers", label: "Movers" },
  { id: "notes", label: "My list" },
  { id: "plan", label: "My plan" },
];

/** The longest the list waits for the league's settings before it stands in. */
export const SETTLE_MS = 8_000;

/** Whether the league's settings are still on their way: no list is drawn for stand-in ones,
 * to be drawn again for the league's (#1642). A visitor with no league at all isn't kept. */
function useAwaiting(setup: LeagueSetup, storage: TextStore): [boolean, () => void] {
  const [settled, setSettled] = useState(false);
  const unread = setup.source.kind === "typed" ? !hasSavedLeague(storage) : !setup.settingsRead;
  const waiting = unread && !settled;
  useEffect(() => {
    if (!waiting) return undefined;
    const timer = setTimeout(() => setSettled(true), SETTLE_MS);
    return () => clearTimeout(timer);
  }, [waiting]);
  return [waiting, () => setSettled(true)];
}

/** The board as it is shown: before a rookie draft, numbered for the rookies alone. */
function useListed(
  board: Result<BoardOut> | null,
  rookies: boolean,
  slots: LeagueSetup["slots"],
): Result<BoardOut> | null {
  return useMemo(
    () =>
      rookies && board?.kind === "ok"
        ? { ...board, value: rookieBoard(board.value, slots) }
        : board,
    [board, rookies, slots],
  );
}

/** What the board is made from. */
function useFormat(setup: LeagueSetup, rookies: boolean): Format {
  const wanted: Format = { ...boardFormat(setup), ...(rookies ? { pool: "rookies" } : {}) };
  // Only a change the board is made from asks the server again (not a draft spot).
  return useMemo(
    () => wanted,
    [
      wanted.scoring,
      wanted.superflex,
      wanted.teams,
      wanted.passTd,
      wanted.tePremium,
      JSON.stringify(wanted.slots),
      wanted.pool,
    ],
  );
}

/** What to say over the list about a league's keepers. */
function KeptNotes({ keeping }: { readonly keeping: Kept | null }): JSX.Element {
  return (
    <>
      {keeping?.unset === true && <p class="otb-empty">{KEEPERS_UNSET}</p>}
      {keeping?.old ? <p class="otb-empty">{keeping.old}</p> : null}
    </>
  );
}

/** Who a chosen keeper league has kept, before its draft. A failed read marks nobody. */
function useKeeping(props: BoardAppProps, token: string, setup: LeagueSetup): Kept | null {
  const { serverUrl, fetch, storage } = props;
  const { kind: site } = setup.source;
  const id = setup.source.kind === "typed" ? null : setup.source.id;
  const [found, setFound] = useState<{ key: string; keeping: Kept | null } | null>(null);
  const key = `${site} ${id ?? ""}`;
  useEffect(() => {
    if (id === null) return undefined;
    let live = true;
    const tell = (keeping: Kept | null): void => {
      if (live) setFound({ key, keeping });
    };
    // Loaded apart: the page stays in its size.
    void import("./keeping-read")
      .then((code) =>
        site === "espn"
          ? code.espnKeeping(fetch, serverUrl, token, id)
          : code.sleeperKeeping(fetch, serverUrl, token, id, storage, () => live),
      )
      .then(tell, () => tell(null));
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, key, storage]);
  return found !== null && found.key === key ? found.keeping : null;
}

/** The cheat sheet's prices for an auction "Your league" (#1541); `null` otherwise. The list
 * is shown meanwhile. */
function useAuction(
  props: BoardAppProps,
  token: string,
  setup: LeagueSetup,
  calls: Counting,
): Auction | null {
  const { serverUrl, fetch, storage } = props;
  const own = calls.off ? undefined : { changed: calls.changed };
  const read = usePrices({ fetch, serverUrl, token }, storage, setup, own);
  return useMemo(
    () => (read === null ? null : { ...read, words: priceWords(read, setup) }),
    [read, setup],
  );
}

type Read = Pick<Auction, "prices" | "failed">;

/** Whose money the prices are for. Said before they are in, so nothing moves. */
function priceWords(read: Read, setup: LeagueSetup): string {
  if (read.failed && read.prices === null) return "prices can't be read right now";
  const settings = sheetSettings(setup);
  const budget = read.prices?.budget ?? settings.budget ?? setup.budget;
  const money = "$";
  const yours = budget === setup.budget ? "" : `; your league has ${money}${setup.budget}`;
  const old = read.failed ? "; the newest can't be read right now" : "";
  return `prices for ${settings.teams} teams with ${money}${budget} each${yours}${old}`;
}

/** Whose money the prices are for, over every view. */
function PriceLine({ words }: { readonly words: string }): JSX.Element {
  return <p class="otb-count">{`${words.charAt(0).toUpperCase()}${words.slice(1)}.`}</p>;
}

/** Whether the person's own calls count in this look, and how often they have changed. */
interface Counting {
  readonly off: boolean;
  readonly changed: number;
}

/** The list for `format`, asked for again when the key, the league's shape or `attempt`
 * changes; `null` while it is on its way, and while the league's settings still are. For a
 * call of the person's own the list stays until the new one is in. */
function useBoard(
  props: BoardAppProps,
  token: string,
  format: Format,
  attempt: number,
  waiting: boolean,
  calls: Counting,
): Result<BoardOut> | null {
  const { serverUrl, storage, fetch } = props;
  const [board, setBoard] = useState<Result<BoardOut> | null>(null);
  const list = useMemo(() => ({}), [fetch, serverUrl, token, format, attempt, waiting, storage]);
  const shown = useRef<object | null>(null);
  useEffect(() => {
    let live = true;
    if (shown.current !== list) setBoard(null);
    shown.current = list;
    if (waiting) return undefined;
    const asked = calls.off ? format : { ...format, ownCalls: true };
    void loadBoard(fetch, serverUrl, token, asked).then((result) => {
      if (!live) return;
      setBoard(result);
      // The next visit asks for this list before its code is in (site/early-start.ts).
      if (result.kind === "ok" && !calls.off) rememberBoardPath(storage, boardPath(asked));
    });
    return () => {
      live = false;
    };
  }, [list, calls.off, calls.changed]);
  return board;
}

interface Calls extends Counting {
  readonly switchOff: (off: boolean) => void;
  /** They changed on the server: the numbers are to be read again. */
  readonly again: () => void;
}

function useCalls(): Calls {
  const [off, switchOff] = useState(false);
  const [changed, setChanged] = useState(0);
  const again = useCallback(() => setChanged((n) => n + 1), []);
  return { off, changed, switchOff, again };
}

/** The line over the list: how many of the person's calls count in it, or why none does. */
function CallsSaid(props: {
  readonly board: BoardOut;
  readonly calls: Calls;
  readonly server: ComponentProps<typeof CallsMade>["server"];
}): JSX.Element {
  const { board, calls, server } = props;
  const gotIt = (): void => void dropEarlier(server).then(calls.again);
  return (
    <>
      <CallsLine
        count={countCalls(board.players)}
        off={calls.off}
        onSwitch={calls.switchOff}
        class="otb-count otb-calls"
      />
      <CallsOverLine over={board.callsOver} onGotIt={gotIt} class="otb-count otb-calls" />
    </>
  );
}

/** What the Board adds to a player's view: his place in the plan, and a call on him. */
function Added(
  props: Omit<ComponentProps<typeof PlanAdding>, "children"> & {
    readonly calls: Calls;
    readonly children: ComponentChildren;
  },
): JSX.Element {
  const { calls, children, ...plan } = props;
  // A call made while they are left out counts again, so that it is seen to.
  const saved = useCallback(() => {
    calls.switchOff(false);
    calls.again();
  }, []);
  return (
    <PlanAdding {...plan}>
      <CallsMade board={plan.board} server={plan.server} onSaved={saved}>
        {children}
      </CallsMade>
    </PlanAdding>
  );
}

/** What the views below read from around them. */
function Sources(props: {
  readonly storage: BoardAppProps["storage"];
  readonly server: ComponentProps<typeof PickSource.Provider>["value"];
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <KindStore.Provider value={props.storage}>
      <PickSource.Provider value={props.server}>{props.children}</PickSource.Provider>
    </KindStore.Provider>
  );
}

/** The other pages about drafts, as small links in one place. */
function BoardLinks(): JSX.Element {
  return (
    <nav class="otb-under" aria-label="More draft pages">
      <a href="/app/schedule/">NFL schedule and byes</a>
      <a href="/app/this-or-that/">Build your list: this or that</a>
      <a href="/app/scoring/">What your scoring changes</a>
      <a href="/app/draft-order/">Draw the draft order</a>
      <a href="/app/away/">Can't make your draft?</a>
      <a href="/app/monday/">Your league, drafted every Monday</a>
      {/* Next season's picks are of interest once this one is over: January to June. */}
      {new Date().getMonth() < 6 && <a href="/app/next-season/">Next season's first picks</a>}
      <a href={HOST_DRAFT}>Run the draft here</a>
    </nav>
  );
}

/** From here the card "Since you last looked" leaves two rows of players in view. */
const CARD_WIDE = "(min-width: 900px)";

/** What changed on the person's list: the read, whether its card stands over the tiers, and
 * how many changes My list has to say otherwise. On a phone it is always My list: the card
 * would leave no player on the screen. */
function useChanges(asked: Parameters<typeof useSince>[0], view: View, listed: boolean) {
  const since = useSince(asked);
  const wide = useWide(CARD_WIDE);
  const news = newsOf(since);
  const { onTop, hold } = useOnTop(news > 0, useCard(), listed && view === "tiers" && wide);
  return { since, onTop, hold, inNotes: onTop || view === "notes" ? 0 : news };
}

/** One line of players; the rest are a press away. */
const ON_TOP = 3;

export function BoardApp(props: BoardAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState<LeagueSetup>(() => loadSetupWithLeague(storage));
  // Before a rookie draft the board is the rookies, until the person asks for everyone.
  const [every, setEvery] = useState(false);
  const rookies = setup.rookie !== undefined && !every;
  const format = useFormat(setup, rookies);
  const [waiting, settle] = useAwaiting(setup, storage);
  const [view, setView] = useView();
  const [attempt, setAttempt] = useState(0);
  const notes = useNotes(props, token, attempt);
  const keeping = useKeeping(props, token, setup);
  const kept = useMemo(() => new Set(keeping?.kept), [keeping]);
  const calls = useCalls();
  const auction = useAuction(props, token, setup, calls);
  // Bargains compare the two prices: when they can't be read there is no such tab.
  // Nor before a rookie draft: the average picks come from full drafts.
  const noGaps = rookies || (auction !== null && auction.failed && auction.prices === null);

  const board = useBoard(props, token, format, attempt, waiting, calls);
  const { shown, noMovers } = useTabs(storage, view, board, noGaps);

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    // A different key starts from a clean league: take what is saved now, not what was open.
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
  };
  const listed = useListed(board, rookies, setup.slots);
  const [spot, needSpot] = useDraftSpot(storage, setup, rookies);
  const signedOut = useSignedOut(token, board?.kind === "needs-key");
  const asked = { serverUrl, token, fetch, off: signedOut };
  const changes = useChanges(asked, shown, board?.kind === "ok");
  if (signedOut) {
    const wrong = board?.kind === "needs-key" && board.wrongKey;
    return <SignInPage page="board" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <Sources storage={props.storage} server={{ fetch, serverUrl, token }}>
        <Added setup={setup} server={{ fetch, serverUrl, token }} board={board} calls={calls}>
          <ListStars notes={notes}>
            <PageHeader page={"board"} />
            <Top
              app={props}
              token={token}
              setup={setup}
              onSetup={setSetup}
              onSettled={settle}
              needSpot={needSpot}
              views={{ shown, noGaps, noMovers, changes: changes.inNotes, onView: setView }}
              rookies={rookies}
              onPool={() => setEvery((on) => !on)}
              keeping={keeping}
              prices={auction?.words}
              calls={calls}
              board={listed}
            />
            {changes.onTop && <SinceCardLater since={changes.since} first={ON_TOP} short />}
            <NoMovers asked={view === "movers" && noMovers} board={listed} />
            <Told
              setup={setup}
              told={{ star: notes.star, spot, auction, kept, rookies, since: changes.since }}
            >
              <Body
                board={changes.hold ? null : listed}
                view={shown}
                twoQb={lineupOf(setup.slots) === "2qb"}
                dynasty={sourceIsDynasty(storage, setup.source)}
                notes={notes}
                onKey={useKey}
                onSeeNotes={() => setView("notes")}
                onRetry={() => setAttempt((n) => n + 1)}
                plan={{ setup, server: { fetch, serverUrl, token }, storage }}
              />
            </Told>
            <DraftsOnly setup={setup} storage={storage} />
            <BoardLinks />
            <SiteFooter />
          </ListStars>
        </Added>
      </Sources>
    </div>
  );
}

/** The person's tags and star over the player view, which draws outside the lists. */
function ListStars(props: { readonly notes: NotesState; readonly children: ComponentChildren }) {
  return (
    <TagsContext.Provider value={props.notes.byId}>
      <StarContext.Provider value={props.notes.star}>
        <PlayerOpener platform="sleeper" noFollow>
          {props.children}
        </PlayerOpener>
      </StarContext.Provider>
    </TagsContext.Provider>
  );
}

/** Kept when the average picks had no moves to show, so the next visit offers no Movers. */
const NO_MOVES_KEY = "ontheclock.board.movers.v1";

/** Whether Movers is left out of the tabs: decided when the page opens, so the row never
 * moves under a thumb; the answer is kept for the next visit. */
function useNoMovers(storage: TextStore, board: Result<BoardOut> | null): boolean {
  const [none] = useState(() => kept(storage, NO_MOVES_KEY) === "none");
  const read = board?.kind === "ok" ? board.value : null;
  useEffect(() => {
    if (read === null) return;
    try {
      storage.setItem(NO_MOVES_KEY, read.adpDays === null ? "none" : "");
    } catch {
      // Blocked storage: the tab is offered and says why it is empty.
    }
  }, [read]);
  return none;
}

function kept(storage: TextStore, key: string): string | null {
  try {
    return storage.getItem(key);
  } catch {
    return null;
  }
}

/** Where an old link to Movers lands while there are none: the Board, and why. */
function NoMovers(props: { readonly asked: boolean; readonly board: Result<BoardOut> | null }) {
  const { board } = props;
  if (!props.asked || board?.kind !== "ok" || board.value.adpDays !== null) return null;
  return <p class="ots-card">{noMovesWords(board.value)}</p>;
}

/** The tab shown, and whether Movers is left out. With moves to show after all, an old link
 * still opens them. */
function useTabs(storage: TextStore, view: View, board: Result<BoardOut> | null, noGaps: boolean) {
  const noMovers = useNoMovers(storage, board);
  const moves = board?.kind === "ok" && board.value.adpDays !== null;
  return { shown: shownView(view, noGaps, noMovers && !moves), noMovers };
}

/** The tab shown: one that isn't offered just now gives way to the tiers. */
function shownView(view: View, noGaps: boolean, noMovers: boolean): View {
  if (noGaps && view === "gaps") return "tiers";
  return noMovers && view === "movers" ? "tiers" : view;
}

const rosterSpots = (slots: LeagueSetup["slots"]): number =>
  Object.values(slots).reduce((sum, n) => sum + (n ?? 0), 0);

/** What "In draft order" needs of the league; null in an auction or before a rookie
 * draft, where there is no such order. */
function useDraftSpot(
  storage: TextStore,
  setup: LeagueSetup,
  rookies: boolean,
): readonly [DraftSpot | null, number] {
  // Counts the asks for a draft spot: each one opens the league bar's box.
  const [needSpot, setNeedSpot] = useState(0);
  const { teams, slot, linear, slots, auction } = setup;
  const rounds = rosterSpots(slots);
  const picks = useMemo(
    () => spotPicks(teams, rounds, slot, linear === true),
    [teams, rounds, slot, linear],
  );
  const setSpot = (): void => setNeedSpot((n) => n + 1);
  return [auction || rookies ? null : { picks, setSpot, storage }, needSpot];
}

/** What stands over the players: the views, the league in a line, and what the list rests on. */
function Top(props: {
  readonly app: BoardAppProps;
  readonly token: string;
  readonly setup: LeagueSetup;
  readonly onSetup: (setup: LeagueSetup) => void;
  readonly onSettled: () => void;
  readonly needSpot: number;
  readonly views: ComponentProps<typeof ViewChoice>;
  readonly rookies: boolean;
  readonly onPool: () => void;
  readonly keeping: ReturnType<typeof useKeeping>;
  /** In an auction, what the prices are for. */
  readonly prices: string | undefined;
  readonly calls: Calls;
  readonly board: ReturnType<typeof useListed>;
}): JSX.Element {
  const { app, setup, board, prices } = props;
  return (
    <div class="otb-top">
      <ViewChoice {...props.views} />
      <LeagueBar
        setup={setup}
        onChange={props.onSetup}
        onSettled={props.onSettled}
        storage={app.storage}
        serverUrl={app.serverUrl}
        token={props.token}
        fetch={app.fetch}
        needSpot={props.needSpot}
        quiet
      />
      <div class="otb-said">
        <PoolLine setup={setup} rookies={props.rookies} onChange={props.onPool} />
        <KeptNotes keeping={props.keeping} />
        {prices !== undefined && <PriceLine words={prices} />}
        {board?.kind === "ok" && <StandIn board={board.value} />}
        {board?.kind === "ok" && (
          <CallsSaid
            board={board.value}
            calls={props.calls}
            server={{ fetch: app.fetch, serverUrl: app.serverUrl, token: props.token }}
          />
        )}
      </div>
    </div>
  );
}

type Given<C> = C extends Context<infer T> ? T : never;

/** What the rows of every view look up. */
function Told(props: {
  readonly setup: LeagueSetup;
  readonly told: {
    readonly star: Given<typeof StarContext>;
    readonly spot: Given<typeof DraftSpotContext>;
    readonly auction: Given<typeof AuctionContext>;
    readonly kept: Given<typeof KeptContext>;
    readonly rookies: boolean;
    readonly since: Given<typeof SinceContext>;
  };
  readonly children: ComponentChildren;
}): JSX.Element {
  const { told } = props;
  return (
    <StarContext.Provider value={told.star}>
      <DraftSpotContext.Provider value={told.spot}>
        <DraftLengthContext.Provider value={props.setup.teams * rosterSpots(props.setup.slots)}>
          <AuctionContext.Provider value={told.auction}>
            <KeptContext.Provider value={told.kept}>
              <RookiesContext.Provider value={told.rookies}>
                <SinceContext.Provider value={told.since}>{props.children}</SinceContext.Provider>
              </RookiesContext.Provider>
            </KeptContext.Provider>
          </AuctionContext.Provider>
        </DraftLengthContext.Provider>
      </DraftSpotContext.Provider>
    </StarContext.Provider>
  );
}

function offered(
  id: View,
  tabs: { readonly shown: View; readonly noGaps: boolean; readonly noMovers: boolean },
): boolean {
  if (id === "gaps") return !tabs.noGaps;
  return id !== "movers" || !tabs.noMovers || tabs.shown === "movers";
}

function ViewChoice(props: {
  readonly shown: View;
  readonly noGaps: boolean;
  readonly noMovers: boolean;
  /** Changes on the person's list that My list has to tell; 0 for none. */
  readonly changes: number;
  readonly onView: (view: View) => void;
}): JSX.Element {
  return (
    <div class="otl-platforms otb-views" role="group" aria-label="Board view">
      {VIEWS.filter((v) => offered(v.id, props)).map((v) => (
        <button
          key={v.id}
          type="button"
          aria-pressed={props.shown === v.id}
          onClick={() => props.onView(v.id)}
        >
          {v.label}
          {v.id === "notes" && props.changes > 0 && (
            <span class="otb-news">
              <span aria-hidden="true">{props.changes}</span>
              <span class="otb-sr">
                , {props.changes} change{props.changes === 1 ? "" : "s"}
              </span>
            </span>
          )}
        </button>
      ))}
    </div>
  );
}

/** The one way from the rookies to everyone, and back. */
function PoolLine(props: {
  readonly setup: LeagueSetup;
  readonly rookies: boolean;
  readonly onChange: () => void;
}): JSX.Element | null {
  if (props.setup.rookie === undefined) return null;
  return (
    <p class="otb-count">
      <button type="button" class="otb-link" onClick={props.onChange}>
        {props.rookies ? "Show every player" : "Show rookies only"}
      </button>
    </p>
  );
}

type PlanNeeds = Pick<ComponentProps<typeof PlanLater>, "setup" | "server" | "storage">;

function Body(props: {
  readonly board: Result<BoardOut> | null;
  readonly view: View;
  /** The league starts two quarterbacks: the superflex list stands in. */
  readonly twoQb: boolean;
  /** The league keeps its players for years: the tiers say they rate one season. */
  readonly dynasty: boolean;
  readonly notes: NotesState;
  readonly onKey: (key: string) => void;
  readonly onSeeNotes: () => void;
  readonly onRetry: () => void;
  readonly plan: PlanNeeds;
}): JSX.Element {
  const { board, notes } = props;
  if (board === null) return <Loading shape="rows">Building your board…</Loading>;
  if (board.kind === "needs-key") return <KeyForm wrongKey={board.wrongKey} onKey={props.onKey} />;
  if (board.kind === "problem")
    return <Problem page what="the Board" message={board.message} onRetry={props.onRetry} />;
  return (
    <>
      {notes.problem !== "" && (
        <p class="otd-problem" role="alert">
          {notes.problem}
        </p>
      )}
      <PasteHost board={board.value} notes={notes}>
        <CompareHost board={board.value} notes={notes}>
          <Chosen
            board={board.value}
            view={props.view}
            twoQb={props.twoQb}
            dynasty={props.dynasty}
            notes={notes}
            onSeeNotes={props.onSeeNotes}
            plan={props.plan}
          />
        </CompareHost>
      </PasteHost>
      <PicksCredit from={board.value.picksFrom} class="otb-count" />
      <About board={board.value} twoQb={props.twoQb} />
    </>
  );
}

function Chosen(props: {
  readonly board: BoardOut;
  readonly view: View;
  readonly twoQb: boolean;
  readonly dynasty: boolean;
  readonly notes: NoteActions;
  readonly onSeeNotes: () => void;
  readonly plan: PlanNeeds;
}): JSX.Element {
  const { board, view, notes } = props;
  const byId = useMemo(
    () => new Map<string, BoardPlayer>(board.players.map((p) => [p.playerId, p])),
    [board],
  );
  switch (view) {
    case "tiers":
      return (
        <TiersView
          board={board}
          twoQb={props.twoQb}
          dynasty={props.dynasty}
          notes={notes}
          onSeeNotes={props.onSeeNotes}
        />
      );
    case "gaps":
      return <GapsView board={board} notes={notes} />;
    case "movers":
      return <MoversView board={board} notes={notes} />;
    case "notes":
      return <NotesLater board={board} players={byId} notes={notes} />;
    case "plan":
      return <PlanLater board={board} notes={notes} {...props.plan} />;
  }
}

/** Said above every view, not only after the list or in the fold under it, when another
 * season's numbers stand in. */
function StandIn(props: { readonly board: BoardOut }): JSX.Element | null {
  const { board } = props;
  if (!board.standsInFor) return null;
  if (listIsNewer(board))
    return (
      <p class="otb-count">
        Average picks are from early {board.adpSeason} drafts, points from {board.season}.
      </p>
    );
  return (
    <p class="otb-count">
      {`${board.season ?? "Last season's"} projections: ${board.standsInFor}'s ${
        board.unread ? "couldn't be read" : "aren't out yet"
      }.`}
    </p>
  );
}

/** One line on where the numbers come from, so nobody mistakes them for magic. */
function About(props: { readonly board: BoardOut; readonly twoQb: boolean }): JSX.Element {
  const { board } = props;
  const season = board.standsInFor
    ? `${board.season ?? "last"} season projections, used ${
        board.unread
          ? `because ${board.standsInFor}'s couldn't be read`
          : `until ${board.standsInFor}'s are out`
      }`
    : `${board.season ?? "This"} season projections`;
  return (
    <details class="otb-about">
      <summary>About these numbers and tiers</summary>
      <p>
        Value is about how many more points a player should score this season than the best one you
        could still find at his position once every team has its starters. Below 0, he is no better
        than the players left over then.
      </p>
      <p>
        {season}
        {board.source ? ` from ${sourceName(board.source)}` : ""}, valued for your format the way
        the live advice does it{board.researchUsed ? ", with our research applied" : ""}. The
        average pick, also called ADP, is from{" "}
        {board.picksFrom === "ffc" ? "Fantasy Football Calculator's" : "Sleeper's"}
        {listIsNewer(board) ? ` ${board.adpSeason}` : ""} list for the format.
        {props.twoQb ? " There is no 2-QB list: this is the superflex one." : ""}
      </p>
      <p>
        Players in a tier are about equal: taking any of them is fine. When a tier is nearly gone,
        the next pick matters more.
      </p>
    </details>
  );
}
