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

import type { BoardOut, BoardPlayer, NoteOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { TOO_MANY, loadBoard, loadNotes, saveNote, type BoardFetch, type Result } from "./load";
import { NotesView } from "./NotesView";
import { GapsView, MoversView, TiersView, type NoteActions } from "./views";
import { PageHeader } from "../site/PageHeader";
import { KeyForm } from "../site/KeyForm";
import { LeagueBar } from "../site/LeagueBar";
import { useDraftReadings } from "../site/draft-reading";
import { GetReady } from "../site/GetReady";
import { loadReady } from "../site/ready";
import { boardFormat, lineupOf, loadSetup, type LeagueSetup } from "../site/league-setup";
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
const VIEWS: readonly { readonly id: View; readonly label: string }[] = [
  { id: "tiers", label: "Tiers" },
  { id: "gaps", label: "Sleepers & reaches" },
  { id: "movers", label: "ADP movers" },
  { id: "notes", label: "My notes" },
];

export function BoardApp(props: BoardAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState<LeagueSetup>(() => loadSetup(storage));
  const wanted = boardFormat(setup);
  // Only a change the board is made from asks the server again (not a draft spot).
  const format = useMemo(
    () => wanted,
    [wanted.scoring, wanted.superflex, wanted.teams, wanted.passTd],
  );
  const [ready, setReady] = useState(() => loadReady(storage));
  const lookAgain = (): void => setReady(loadReady(storage));
  const [view, setView] = useState<View>("tiers");
  const [attempt, setAttempt] = useState(0);
  const [board, setBoard] = useState<Result<BoardOut> | null>(null);
  const notes = useNotes(props, token, attempt);
  // Asked only for a chosen league: a typed one has no list to put the answer in.
  const readings = useDraftReadings(fetch, serverUrl, token, setup.source.kind !== "typed");

  useEffect(() => {
    let live = true;
    setBoard(null);
    void loadBoard(fetch, serverUrl, token, format).then((result) => {
      if (live) setBoard(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, format, attempt]);

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    // A different key starts from a clean league: take what is saved now, not what was open.
    setSetup(loadSetup(storage));
    setReady(loadReady(storage));
    setToken(key);
  };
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
          storage={storage}
          serverUrl={serverUrl}
          token={token}
          fetch={fetch}
          onFacts={lookAgain}
          {...(lineupOf(setup.slots) === "2qb"
            ? { note: "This page has no 2-QB list: it shows the superflex one." }
            : {})}
        />
        <GetReady setup={setup} ready={ready} readings={readings} />
        <div class="otl-platforms otb-views" role="group" aria-label="Board view">
          {VIEWS.map((v) => (
            <button
              key={v.id}
              type="button"
              aria-pressed={view === v.id}
              onClick={() => setView(v.id)}
            >
              {v.label}
            </button>
          ))}
        </div>
        <Body
          board={board}
          view={view}
          notes={notes}
          onKey={useKey}
          onSeeNotes={() => setView("notes")}
          onRetry={() => setAttempt((n) => n + 1)}
        />
        <SiteFooter />
      </PlayerOpener>
    </div>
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
  readonly notes: NotesState;
  readonly onKey: (key: string) => void;
  readonly onSeeNotes: () => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { board, notes } = props;
  if (board === null)
    return (
      <div class="otb-loading">
        <p class="otb-count" role="status">
          Building your board…
        </p>
        <div class="ots-skel" aria-hidden="true">
          {Array.from({ length: 8 }, (_, i) => (
            <i key={i} />
          ))}
        </div>
      </div>
    );
  if (board.kind === "needs-key") return <KeyForm wrongKey={board.wrongKey} onKey={props.onKey} />;
  if (board.kind === "problem")
    return <Problem page what="the tier list" message={board.message} onRetry={props.onRetry} />;
  return (
    <>
      {notes.problem !== "" && (
        <p class="otd-problem" role="alert">
          {notes.problem}
        </p>
      )}
      <StandIn board={board.value} />
      <Chosen board={board.value} view={props.view} notes={notes} onSeeNotes={props.onSeeNotes} />
      <About board={board.value} />
    </>
  );
}

function Chosen(props: {
  readonly board: BoardOut;
  readonly view: View;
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
      return <TiersView board={board} notes={notes} onSeeNotes={props.onSeeNotes} />;
    case "gaps":
      return <GapsView board={board} notes={notes} />;
    case "movers":
      return <MoversView board={board} notes={notes} />;
    case "notes":
      return <NotesView board={board} players={byId} notes={notes} />;
  }
}

/** Said above the list, not only in the fold under it, when another season's numbers stand in. */
function StandIn(props: { readonly board: BoardOut }): JSX.Element | null {
  const { board } = props;
  if (!board.standsInFor) return null;
  return (
    <p class="otb-count">
      These are {board.season ?? "last"} season projections,{" "}
      {board.unread
        ? `because ${board.standsInFor}'s could not be read`
        : `until ${board.standsInFor}'s are out`}
      .
    </p>
  );
}

/** One line on where the numbers come from, so nobody mistakes them for magic. */
function About(props: { readonly board: BoardOut }): JSX.Element {
  const { board } = props;
  const season = board.standsInFor
    ? `${board.season ?? "last"} season projections, standing in ${
        board.unread
          ? `because ${board.standsInFor}'s could not be read`
          : `until ${board.standsInFor}'s are out`
      }`
    : `${board.season ?? "This"} season projections`;
  return (
    <details class="otb-about">
      <summary>About these numbers and tiers</summary>
      <p>
        {season}
        {board.source ? ` (${board.source})` : ""}, valued for your format the way the live advice
        does it{board.researchUsed ? ", with our research applied" : ""}. ADP is Sleeper's list for
        the format.
      </p>
      <p>
        Players in a tier are close enough in value that taking any of them is fine. When a tier is
        nearly gone, the next pick matters more.
      </p>
    </details>
  );
}
