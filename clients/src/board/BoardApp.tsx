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
import type { ComponentChildren, ComponentProps, JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import { rememberBoardPath } from "../core/early";
import type { BoardOut, BoardPlayer, SheetSettings } from "../core/api.gen";
import { sourceName } from "../core/words";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { boardPath, loadBoard, type BoardFetch, type Format, type Result } from "./load";
import { rookieBoard, listIsNewer } from "./model";
import { listTag } from "../core/my-list";
import { useNotes, type NotesState } from "./use-notes";
import { useView, type View } from "./use-view";
import { DraftSpotContext, type DraftSpot } from "./DraftOrder";
import { spotPicks } from "../core/pick-order";
import { StarContext } from "../ui/tags";
import { KindStore } from "./ChartChoice";
import { PasteHost } from "./paste-host";
import { NotesLater } from "./notes-later";
import { SinceLookedLater } from "./since-later";
import { PlanLater } from "./plan-later";
import { PlanAdding } from "./plan-add-later";
import {
  AuctionContext,
  CompareHost,
  GapsView,
  KeptContext,
  MoversView,
  RookiesContext,
  TiersView,
  type Auction,
  type NoteActions,
} from "./views";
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
  { id: "notes", label: "My notes" },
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
function useAuction(props: BoardAppProps, token: string, setup: LeagueSetup): Auction | null {
  const { serverUrl, fetch } = props;
  // In an auction every team starts alike: the spot changes nothing.
  const asked = setup.auction ? JSON.stringify({ ...sheetSettings(setup), slot: 1 }) : null;
  const [found, setFound] = useState<({ asked: string } & Read) | null>(null);
  useEffect(() => {
    if (asked === null) return undefined;
    let live = true;
    const answered = (prices: Read["prices"]): void => {
      if (live) setFound({ asked, prices, failed: prices === null });
    };
    // A sheet we can't read counts as no prices too.
    void import("./prices")
      .then((code) => code.loadPrices(fetch, serverUrl, token, JSON.parse(asked) as SheetSettings))
      .then(answered, () => answered(null));
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, asked]);
  return useMemo(() => {
    if (asked === null) return null;
    const read = found?.asked === asked ? found : { prices: null, failed: false };
    return { ...read, words: priceWords(read, setup) };
  }, [asked, found, setup]);
}

type Read = Pick<Auction, "prices" | "failed">;

/** Whose money the prices are for. Said before they are in, so nothing moves. */
function priceWords(read: Read, setup: LeagueSetup): string {
  if (read.failed) return "prices can't be read right now";
  const settings = sheetSettings(setup);
  const budget = read.prices?.budget ?? settings.budget ?? setup.budget;
  const money = "$";
  const yours = budget === setup.budget ? "" : `; your league has ${money}${setup.budget}`;
  return `prices for ${settings.teams} teams with ${money}${budget} each${yours}`;
}

/** Whose money the prices are for, over every view. */
function PriceLine({ words }: { readonly words: string }): JSX.Element {
  return <p class="otb-count">{`${words.charAt(0).toUpperCase()}${words.slice(1)}.`}</p>;
}

/** The list for `format`, asked for again when the key, the league's shape or `attempt`
 * changes; `null` while it is on its way, and while the league's settings still are. */
function useBoard(
  props: BoardAppProps,
  token: string,
  format: Format,
  attempt: number,
  waiting: boolean,
): Result<BoardOut> | null {
  const { serverUrl, storage, fetch } = props;
  const [board, setBoard] = useState<Result<BoardOut> | null>(null);
  useEffect(() => {
    let live = true;
    setBoard(null);
    if (waiting) return undefined;
    void loadBoard(fetch, serverUrl, token, format).then((result) => {
      if (!live) return;
      setBoard(result);
      // The next visit asks for this list before its code is in (site/early-start.ts).
      if (result.kind === "ok") rememberBoardPath(storage, boardPath(format));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, format, attempt, waiting, storage]);
  return board;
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

/** Whether anyone is on the person's list, a star just given included. */
const hasList = ({ byId }: NotesState): boolean =>
  [...byId.keys()].some((id) => listTag(byId, id) !== null);

/** The header, and under it what changed on the person's list. */
function Top(props: ComponentProps<typeof SinceLookedLater>): JSX.Element {
  return (
    <>
      <PageHeader page={"board"} />
      <SinceLookedLater {...props} />
    </>
  );
}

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
  const auction = useAuction(props, token, setup);
  // Bargains compare the two prices: without them there is no such tab.
  // Nor before a rookie draft: the average picks come from full drafts.
  const noGaps = rookies || (auction !== null && auction.prices === null);
  const shown: View = noGaps && view === "gaps" ? "tiers" : view;

  const board = useBoard(props, token, format, attempt, waiting);

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    // A different key starts from a clean league: take what is saved now, not what was open.
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
  };
  const listed = useListed(board, rookies, setup.slots);
  const [needSpot, setNeedSpot] = useState(0);
  const spot = useDraftSpot(storage, setup, rookies, () => setNeedSpot((n) => n + 1));
  const signedOut = useSignedOut(token, board?.kind === "needs-key");
  if (signedOut) {
    const wrong = board?.kind === "needs-key" && board.wrongKey;
    return <SignInPage page="board" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <Sources storage={props.storage} server={{ fetch, serverUrl, token }}>
        <PlanAdding setup={setup} server={{ fetch, serverUrl, token }} board={board}>
          <PlayerOpener platform="sleeper">
            <Top serverUrl={serverUrl} token={token} fetch={fetch} listed={hasList(notes)} />
            <LeagueBar
              setup={setup}
              onChange={setSetup}
              onSettled={settle}
              storage={storage}
              serverUrl={serverUrl}
              token={token}
              fetch={fetch}
              needSpot={needSpot}
            />
            <DraftsOnly setup={setup} storage={storage} />
            <ViewChoice shown={shown} noGaps={noGaps} onView={setView} />
            <PoolLine setup={setup} rookies={rookies} onChange={() => setEvery((on) => !on)} />
            <KeptNotes keeping={keeping} />
            {auction !== null && <PriceLine words={auction.words} />}
            <StarContext.Provider value={notes.star}>
              <DraftSpotContext.Provider value={spot}>
                <AuctionContext.Provider value={auction}>
                  <KeptContext.Provider value={kept}>
                    <RookiesContext.Provider value={rookies}>
                      <Body
                        board={listed}
                        view={shown}
                        twoQb={lineupOf(setup.slots) === "2qb"}
                        dynasty={sourceIsDynasty(storage, setup.source)}
                        notes={notes}
                        onKey={useKey}
                        onSeeNotes={() => setView("notes")}
                        onRetry={() => setAttempt((n) => n + 1)}
                        plan={{ setup, server: { fetch, serverUrl, token }, storage }}
                      />
                    </RookiesContext.Provider>
                  </KeptContext.Provider>
                </AuctionContext.Provider>
              </DraftSpotContext.Provider>
            </StarContext.Provider>
            <BoardLinks />
            <SiteFooter />
          </PlayerOpener>
        </PlanAdding>
      </Sources>
    </div>
  );
}

/** What "In draft order" needs of the league; null in an auction or before a rookie
 * draft, where there is no such order. */
function useDraftSpot(
  storage: TextStore,
  setup: LeagueSetup,
  rookies: boolean,
  setSpot: () => void,
): DraftSpot | null {
  const { teams, slot, linear, slots, auction } = setup;
  const rounds = Object.values(slots).reduce((sum, n) => sum + (n ?? 0), 0);
  const picks = useMemo(
    () => spotPicks(teams, rounds, slot, linear === true),
    [teams, rounds, slot, linear],
  );
  return auction || rookies ? null : { picks, setSpot, storage };
}

function ViewChoice(props: {
  readonly shown: View;
  readonly noGaps: boolean;
  readonly onView: (view: View) => void;
}): JSX.Element {
  return (
    <div class="otl-platforms otb-views" role="group" aria-label="Board view">
      {VIEWS.filter((v) => !(props.noGaps && v.id === "gaps")).map((v) => (
        <button
          key={v.id}
          type="button"
          aria-pressed={props.shown === v.id}
          onClick={() => props.onView(v.id)}
        >
          {v.label}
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
      <StandIn board={board.value} />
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
        Average picks are from early {board.adpSeason} drafts. Points are {board.season}&#39;s until
        the new ones are out.
      </p>
    );
  return (
    <p class="otb-count">
      These are {board.season ?? "last"} season projections,{" "}
      {board.unread
        ? `because ${board.standsInFor}'s couldn't be read`
        : `until ${board.standsInFor}'s are out`}
      .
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
