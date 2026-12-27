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
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import { rememberBoardPath } from "../core/early";
import type { BoardOut, BoardPlayer, NoteOut, SheetSettings } from "../core/api.gen";
import { sourceName } from "../core/words";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import {
  TOO_MANY,
  boardPath,
  loadBoard,
  loadNotes,
  saveNote,
  type BoardFetch,
  type Format,
  type Result,
} from "./load";
import { rookieBoard } from "./model";
import { NotesView } from "./NotesView";
import {
  AuctionContext,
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
import { SiteFooter } from "../ui/SiteNav";

export interface BoardAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: BoardFetch;
  /** Waits this long (ms); tests pass a quick one. */
  readonly wait?: (ms: number) => Promise<void>;
}

/** How long a load waits after a 429 before it goes on. */
const RATE_WAIT_MS = 65_000;

type View = "tiers" | "gaps" | "movers" | "notes";
/** The page's views, in the order of their buttons. */
export const VIEWS: readonly { readonly id: View; readonly label: string }[] = [
  { id: "tiers", label: "Tiers" },
  { id: "gaps", label: "Bargains & overpriced" },
  { id: "movers", label: "Moving up & down" },
  { id: "notes", label: "My notes" },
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

/** The same words on their own, for the views with no count line to join. */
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

export function BoardApp(props: BoardAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState<LeagueSetup>(() => loadSetupWithLeague(storage));
  // Before a rookie draft the board is the rookies, until the person asks for everyone.
  const [every, setEvery] = useState(false);
  const rookies = setup.rookie !== undefined && !every;
  const format = useFormat(setup, rookies);
  const [waiting, settle] = useAwaiting(setup, storage);
  const [view, setView] = useState<View>("tiers");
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
  const signedOut = useSignedOut(token, board?.kind === "needs-key");
  if (signedOut) {
    const wrong = board?.kind === "needs-key" && board.wrongKey;
    return <SignInPage page="board" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader page={"board"} />
        <LeagueBar
          setup={setup}
          onChange={setSetup}
          onSettled={settle}
          storage={storage}
          serverUrl={serverUrl}
          token={token}
          fetch={fetch}
        />
        <DraftsOnly setup={setup} storage={storage} />
        <ViewChoice shown={shown} noGaps={noGaps} onView={setView} />
        {setup.rookie !== undefined && (
          <PoolLine rookies={rookies} onChange={() => setEvery((on) => !on)} />
        )}
        <KeptNotes keeping={keeping} />
        {auction !== null && shown !== "tiers" && <PriceLine words={auction.words} />}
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
              />
            </RookiesContext.Provider>
          </KeptContext.Provider>
        </AuctionContext.Provider>
        <SiteFooter />
      </PlayerOpener>
    </div>
  );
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
  readonly rookies: boolean;
  readonly onChange: () => void;
}): JSX.Element {
  return (
    <p class="otb-count">
      <button type="button" class="otb-link" onClick={props.onChange}>
        {props.rookies ? "Show every player" : "Show rookies only"}
      </button>
    </p>
  );
}

interface NotesState extends NoteActions {
  readonly problem: string;
}

/** The person's notes: read once per key, saved one at a time. A failed save keeps
 * what was there and says why. */
function useNotes(props: BoardAppProps, token: string, attempt: number): NotesState {
  const { serverUrl, fetch } = props;
  const [byId, setById] = useState<ReadonlyMap<string, NoteOut>>(new Map());
  const [problem, setProblem] = useState("");
  const [readFailed, setReadFailed] = useState(false);
  useEffect(() => {
    let live = true;
    void loadNotes(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      setReadFailed(result.kind !== "ok");
      if (result.kind !== "ok") return;
      setById(new Map(result.value.map((n) => [n.playerId, n])));
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  const save: NoteActions["save"] = async (playerId, tag, note) => {
    const result = await saveNote(fetch, serverUrl, token, playerId, tag, note);
    if (result.kind !== "ok") {
      setProblem(result.kind === "problem" ? result.message : "Your access key is needed.");
      return false;
    }
    setProblem("");
    setById((old) => {
      const next = new Map(old);
      if (result.value === null) next.delete(playerId);
      else next.set(playerId, result.value);
      return next;
    });
    return true;
  };
  const readAll: NoteActions["readAll"] = async () => {
    const result = await loadNotes(fetch, serverUrl, token);
    setReadFailed(result.kind !== "ok");
    if (result.kind !== "ok") return null;
    const all = new Map(result.value.map((n) => [n.playerId, n]));
    setById(all);
    return all;
  };
  const restore: NoteActions["restore"] = async (list, onWait) => {
    const wait = props.wait ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
    let done = 0;
    for (const n of list) {
      let result = await saveNote(fetch, serverUrl, token, n.playerId, n.tag, n.note);
      // The server takes about 240 requests a minute from one address: wait, then go on.
      for (
        let tries = 0;
        tries < 3 && result.kind === "problem" && result.message === TOO_MANY;
        tries++
      ) {
        onWait?.();
        await wait(RATE_WAIT_MS);
        result = await saveNote(fetch, serverUrl, token, n.playerId, n.tag, n.note);
      }
      if (result.kind !== "ok")
        return {
          done,
          failed: result.kind === "problem" ? result.message : "Your access key is needed.",
        };
      const saved = result.value;
      setById((old) => {
        const next = new Map(old);
        if (saved === null) next.delete(n.playerId);
        else next.set(n.playerId, saved);
        return next;
      });
      done += 1;
    }
    return { done, failed: null };
  };
  return { byId, save, readFailed, readAll, restore, problem };
}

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
      {props.view === "tiers" ? null : <StandIn board={board.value} />}
      <Chosen
        board={board.value}
        view={props.view}
        twoQb={props.twoQb}
        dynasty={props.dynasty}
        notes={notes}
        onSeeNotes={props.onSeeNotes}
      />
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
      return <NotesView board={board} players={byId} notes={notes} />;
  }
}

/** Said above the other views (the tiers say it in their count), not only in the fold under it, when another season's numbers stand in. */
function StandIn(props: { readonly board: BoardOut }): JSX.Element | null {
  const { board } = props;
  if (!board.standsInFor) return null;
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
        average pick, also called ADP, is from Sleeper's list for the format.
        {props.twoQb ? " There is no 2-QB list: this is the superflex one." : ""}
      </p>
      <p>
        Players in a tier are about equal: taking any of them is fine. When a tier is nearly gone,
        the next pick matters more.
      </p>
    </details>
  );
}
