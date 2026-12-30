/**
 * This or that (issue #2711): two players at a time, tap the one you'd rather have, and
 * your own list makes itself. Display and your list only: it reads our ranking to start
 * from and never an average pick, and no advice reads what it saves.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import { loadBoard, type BoardFetch, type Result } from "../board/load";
import { useNotes, type NotesState } from "../board/use-notes";
import { listNow } from "../board/rankings-text";
import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { Loading } from "../league/Loading";
import { useViewFacts } from "../league/around-facts";
import { PlayerOpener } from "../player/Tap";
import { boardFormat, type LeagueSetup } from "../site/league-setup";
import { PricesContext, usePrices } from "../site/use-prices";
import { loadSetupWithLeague } from "../site/league-link";
import { useHeadingOnNew } from "../site/AgainButton";
import { KeyForm } from "../site/KeyForm";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PicturesFrom } from "../ui/pics";
import { SiteFooter } from "../ui/SiteNav";
import { startList } from "./model";
import { keepProgress, readProgress, type Progress } from "./progress";
import { Round } from "./Round";
import { goOnWords, Setup } from "./Setup";

export interface ThisOrThatAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: BoardFetch;
}

function useBoard(
  props: ThisOrThatAppProps,
  token: string,
  setup: LeagueSetup,
  attempt: number,
): Result<BoardOut> | null {
  const { serverUrl, fetch } = props;
  const [board, setBoard] = useState<Result<BoardOut> | null>(null);
  useEffect(() => {
    let live = true;
    setBoard(null);
    void loadBoard(fetch, serverUrl, token, boardFormat(setup)).then((got) => {
      if (live) setBoard(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, setup, attempt]);
  return board;
}

/** The round kept on this device, if every player in it is still on the board. */
function kept(storage: TextStore, players: ReadonlyMap<string, BoardPlayer>): Progress | null {
  const found = readProgress(storage);
  return found !== null && found.start.every((id) => players.has(id)) ? found : null;
}

function Play(props: {
  readonly app: ThisOrThatAppProps;
  readonly token: string;
  readonly board: BoardOut;
  readonly notes: NotesState;
}): JSX.Element {
  const { app, token, notes } = props;
  const { storage, serverUrl, fetch } = app;
  const players = useMemo(
    () => new Map(props.board.players.map((p) => [p.playerId, p])),
    [props.board],
  );
  const [progress, setProgress] = useState(() => kept(storage, players));
  // Details shows what the Board knows of him: before a draft the league has no numbers.
  const [day] = useState(() => ({ setup: loadSetupWithLeague(storage) }));
  const facts = useViewFacts({ fetch, serverUrl, token, day }, props.board, null);
  const prices = usePrices({ fetch, serverUrl, token }, storage, day.setup);
  const shown =
    facts === null ? players : new Map([...players].map(([id, p]) => [id, { ...p, ...facts(p) }]));
  /** A round left unfinished waits behind "Go on", on the first screen. */
  const [waiting, setWaiting] = useState(progress !== null);
  const [saved, setSaved] = useState(false);
  const [unread, setUnread] = useState(false);
  const change = (next: Progress | null): void => {
    keepProgress(storage, next);
    setProgress(next);
    setSaved(false);
    setWaiting(false);
  };
  const order = notes.listOrder?.players ?? null;
  // Start and Start over take their own buttons away.
  useHeadingOnNew(progress === null || waiting ? "setup" : "round");
  const start = (position: string | null, depth: number): void => {
    void notes.readAll().then((all) => {
      setUnread(all === null);
      if (all === null || order === null) return;
      const avoid = new Set(
        [...all.values()].filter((n) => n.tag === "avoid").map((n) => n.playerId),
      );
      const ids = startList(props.board.players, listNow(all, order), avoid, position, depth);
      change({ position, start: ids, answers: [] });
    });
  };
  if (progress === null || waiting) {
    return (
      <>
        {(unread || (notes.listOrder?.readFailed === true && order === null)) && (
          <p class="otd-problem" role="alert">
            Your list couldn't be read, so this can't start just now. Reload to try again.
          </p>
        )}
        <Setup
          ready={order !== null}
          onStart={start}
          {...(progress === null
            ? {}
            : { goOn: { words: goOnWords(progress), onGo: () => setWaiting(false) } })}
        />
      </>
    );
  }
  return (
    <>
      {saved && <p class="ot-sr">This round is saved.</p>}
      <PricesContext.Provider value={prices}>
        <Round
          progress={progress}
          players={shown}
          notes={notes}
          place={{ fetch, serverUrl, token, storage, platform: "sleeper", leagueId: "" }}
          onProgress={change}
          onSaved={() => {
            // Kept on screen for its Undo; a page opened again starts fresh.
            keepProgress(storage, null);
            setSaved(true);
          }}
          onStartOver={() => change(null)}
        />
      </PricesContext.Provider>
    </>
  );
}

export function ThisOrThatApp(props: ThisOrThatAppProps): JSX.Element {
  const { storage, serverUrl, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [setup, setSetup] = useState<LeagueSetup>(() => loadSetupWithLeague(storage));
  const [attempt, setAttempt] = useState(0);
  const notes = useNotes(props, token, attempt);
  const board = useBoard(props, token, setup, attempt);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSetup(loadSetupWithLeague(storage));
    setToken(key);
  };
  const signedOut = useSignedOut(token, board?.kind === "needs-key");
  if (signedOut) {
    const wrong = board?.kind === "needs-key" && board.wrongKey;
    return <SignInPage page="board" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      {/* The board's ids are Sleeper's, whatever site the person's league is on. */}
      <PicturesFrom platform="sleeper">
        <PlayerOpener
          platform="sleeper"
          storage={storage}
          serverUrl={serverUrl}
          token={token}
          fetch={fetch}
          chosen
        >
          <PageHeader
            page={null}
            heading="This or that"
            line="Tap the player you'd rather have. Your list makes itself."
            help="this-or-that"
            back
          />
          {board === null ? (
            <Loading>Getting the players…</Loading>
          ) : board.kind === "ok" ? (
            <Play app={props} token={token} board={board.value} notes={notes} />
          ) : board.kind === "needs-key" ? (
            <KeyForm wrongKey={board.wrongKey} onKey={useKey} />
          ) : (
            <Problem
              what="the players"
              message={board.message}
              onRetry={() => setAttempt((n) => n + 1)}
              page
            />
          )}
        </PlayerOpener>
      </PicturesFrom>
      <SiteFooter />
    </div>
  );
}
