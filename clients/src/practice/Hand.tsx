/**
 * The board of a draft the person enters by hand (the backup for a draft room the page
 * can't read): who is on the clock, a name box that stays ready, and the picks so far.
 *
 * Built for a hurry: the box is focused after every pick, Enter takes the first match
 * (the page says who that is before it is pressed), and a wrong pick is one press of
 * "Undo" away. The list of matches is there for a finger.
 */
import { NEEDS_HTTPS } from "../core/words";
import type { ComponentChildren, JSX, RefObject } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { PicksSoFar, PlayerList, type Failure, type Sender } from "./Board";
import { PastePicks } from "./PastePicks";
import {
  endPractice,
  makePick,
  playersLeft,
  practiceState,
  undoPick,
  type Client,
  type PracticePlayer,
  type PracticeState,
} from "./load";

const UNLISTED = "unlisted";

/** "4.07, Team 6": whose pick it is. */
export function pickLine(draft: PracticeState): string {
  const clock = draft.clock;
  if (clock === null) return "";
  const place = `${clock.round}.${String(clock.roundPick).padStart(2, "0")}`;
  return `${place}, ${draft.yourTurn ? "your pick" : (draft.clockTeam ?? "next team")}`;
}

export function describe(player: PracticePlayer): string {
  return `${player.name} (${[player.position, player.nflTeam].filter(Boolean).join(", ")})`;
}

const RETRY_FIRST_MS = 2000;
const RETRY_LAST_MS = 30_000;

/** Only a server that doesn't answer, or answers 5xx, is worth asking again (a refused key
 * or "too many requests" only gets worse from it); the wait doubles each time. */
function retryAfter(answer: { status: number; message: string }, failures: number): number | null {
  const silent = answer.status === 0 && answer.message !== NEEDS_HTTPS;
  if (!silent && answer.status < 500) return null;
  return Math.min(RETRY_LAST_MS, RETRY_FIRST_MS * 2 ** failures);
}

/** Looks up the players left for a name; returns what stops it. A draft the server no
 * longer has leads to the offer to start again from the picks; any other failure is tried
 * again, ever less often, so a short outage doesn't stick. */
function lookUp(
  api: Client,
  draftId: string,
  query: string,
  failures: { current: number },
  on: {
    found: (players: readonly PracticePlayer[]) => void;
    failed: (message: string) => void;
    gone: (status: number) => void;
    again: () => void;
  },
): () => void {
  let live = true;
  let timer: ReturnType<typeof setTimeout> | undefined;
  void playersLeft(api, draftId, query, null).then((answer) => {
    if (!live) return;
    if (answer.ok) {
      failures.current = 0;
      on.found(answer.value);
      return;
    }
    on.failed(answer.message);
    if (answer.status === 404) on.gone(404);
    const wait = retryAfter(answer, failures.current);
    if (wait === null) return;
    failures.current += 1;
    timer = setTimeout(on.again, wait);
  });
  return () => {
    live = false;
    clearTimeout(timer);
  };
}

/** The players matching `query`, and which query they are for (so Enter never takes a
 * match of what was typed a moment ago). */
export function useMatches(
  api: Client,
  draft: PracticeState,
  query: string,
  onGone: (status: number) => void,
): {
  readonly players: readonly PracticePlayer[];
  readonly forQuery: string | null;
  problem: string | null;
} {
  const [found, setFound] = useState<{
    players: readonly PracticePlayer[];
    forQuery: string;
  } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [again, setAgain] = useState(0);
  const failures = useRef(0);
  useEffect(
    () =>
      lookUp(api, draft.draftId, query, failures, {
        found: (players) => {
          setFound({ players, forQuery: query });
          setProblem(null);
        },
        failed: setProblem,
        gone: onGone,
        again: () => setAgain((n) => n + 1),
      }),
    [api, draft.draftId, draft.picksMade, query, again],
  );
  return { players: found?.players ?? [], forQuery: found?.forQuery ?? null, problem };
}

/** The box is ready on arrival, and empty again after a pick or an undo (before the new
 * board is painted, so a key pressed right after it lands in the box). */
function useReadyBox(
  draft: PracticeState,
  input: RefObject<HTMLInputElement | null>,
  onBoardChange: () => void,
): void {
  const board = useRef("");
  useLayoutEffect(() => {
    const now = `${draft.draftId}:${draft.picksMade}`;
    if (board.current !== "" && board.current !== now) onBoardChange();
    board.current = now;
    input.current?.focus();
  }, [draft.picksMade, draft.draftId]);
}

// Gives the letters back after a failed send, but only if the reloaded board has not moved
// past this pick (a lost answer may mean the server already has it).
function giveBack(
  state: PracticeState | null,
  was: number,
  typedText: string,
  setQuery: (update: (now: string) => string) => void,
): PracticeState | null {
  if (state === null || state.picksMade <= was) {
    setQuery((now) => (now === "" ? typedText : now));
  }
  return state;
}

/** What is typed, who it matches, and what pressing Enter does about it. */
function useEntry(
  api: Client,
  draft: PracticeState,
  sender: Sender,
  onGone: (status: number) => void,
): {
  readonly query: string;
  readonly setQuery: (query: string) => void;
  readonly input: RefObject<HTMLInputElement | null>;
  readonly players: readonly PracticePlayer[];
  readonly first: PracticePlayer | null;
  readonly looking: boolean;
  readonly problem: string | null;
  readonly take: (player: PracticePlayer) => void;
  readonly takeUnlisted: () => void;
  readonly enter: () => void;
  readonly typed: () => void;
  readonly undo: () => void;
} {
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const wanted = useRef(false);
  const typed = query.trim();
  const { players, forQuery, problem } = useMatches(api, draft, typed, onGone);
  const ready = forQuery === typed;
  const first = ready && typed !== "" ? (players[0] ?? null) : null;
  // After a failed send the page shows the board as the server has it now (another tab, or
  // an answer that was lost, may have changed it), so nothing is entered twice or skipped.
  const fresh = async (failed: Failure): Promise<PracticeState | null> =>
    failed.status === 401 || failed.status === 403 || failed.status === 404
      ? null
      : (() => practiceState(api, draft.draftId).then((a) => (a.ok ? a.value : null)))();
  // The letters go with the pick, so what is typed next is for the next pick; a refused
  // pick gives them back (unless something else was typed meanwhile).
  const send = (playerId: string, typedText: string): void => {
    if (sender.busy) return;
    wanted.current = false;
    setQuery("");
    sender.send(
      // Kept players are on the board already, so the next pick is the clock's.
      () => makePick(api, draft.draftId, playerId, draft.clock?.pickNo ?? draft.picksMade + 1),
      async (failed) => giveBack(await fresh(failed), draft.picksMade, typedText, setQuery),
    );
  };
  const take = (player: PracticePlayer): void => send(player.playerId, query);
  const takeUnlisted = (): void => send(UNLISTED, query);
  const undo = (): void => sender.send(() => undoPick(api, draft.draftId, draft.picksMade), fresh);
  const nobody = "Nobody left matches that. Try part of the last name.";
  // Letters typed while a pick was on its way belong to the next pick: they stay.
  useReadyBox(draft, input, () => {
    wanted.current = false;
  });
  // Enter pressed before the matches for the typed name arrived: take them when they do.
  useEffect(() => {
    if (!wanted.current || !ready) return;
    wanted.current = false;
    if (first !== null) take(first);
    else sender.setProblem(nobody);
  }, [ready, forQuery, players]);
  const enter = (): void => {
    if (sender.busy || draft.complete) return;
    if (typed === "") sender.setProblem("Type part of a name first.");
    else if (!ready) wanted.current = true;
    else if (first === null) sender.setProblem(nobody);
    else take(first);
  };
  return {
    query,
    setQuery,
    input,
    players,
    first,
    looking: typed !== "" && !ready,
    problem,
    take,
    takeUnlisted,
    enter,
    typed: () => {
      wanted.current = false; // typing on cancels an Enter that was waiting for matches
    },
    undo,
  };
}

/** The name box: Enter takes the first match, and the line under it says who that is. */
function EnterBox(props: {
  readonly entry: ReturnType<typeof useEntry>;
  readonly busy: boolean;
}): JSX.Element {
  const { query, setQuery, input, first, looking, enter } = props.entry;
  const typed = query.trim() !== "";
  return (
    <form
      class="otp-enter"
      onSubmit={(event) => {
        event.preventDefault();
        enter();
      }}
    >
      <input
        ref={input}
        type="text"
        value={query}
        placeholder="Type a name, press Enter"
        aria-label="Player picked"
        aria-describedby="otp-enter-takes"
        enterKeyHint="done"
        autocomplete="off"
        autocapitalize="off"
        spellcheck={false}
        onInput={(e) => {
          props.entry.typed();
          setQuery(e.currentTarget.value);
        }}
      />
      <button type="submit" disabled={props.busy || (typed && !looking && first === null)}>
        Enter pick
      </button>
      <p id="otp-enter-takes" class="otp-takes" role="status" aria-live="polite">
        {!typed ? (
          "Enter takes the player you typed."
        ) : looking ? (
          "Looking…"
        ) : first === null ? (
          "Nobody left matches."
        ) : (
          <>
            Enter takes <strong>{describe(first)}</strong>
          </>
        )}
      </p>
    </form>
  );
}

/** Ends the draft and drops the browser's copy of its picks, after asking when picks would
 * be lost. */
export function EndDraft(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly onEnded: () => void;
}): JSX.Element {
  const [asking, setAsking] = useState(false);
  // Kept players are the league's, not typed here.
  const auction = props.draft.auction !== null;
  const n = auction ? props.draft.picksMade : props.draft.entered.length;
  const what = auction ? "sale" : "pick";
  const end = (): void => {
    void endPractice(props.api, props.draft.draftId).then(() => props.onEnded());
  };
  if (!asking) {
    return (
      <button
        type="button"
        class="otp-secondary"
        onClick={() => (n === 0 || props.draft.complete ? end() : setAsking(true))}
      >
        New draft
      </button>
    );
  }
  return (
    <div class="otp-confirm" role="group" aria-label="End this draft">
      <span>
        End this draft and drop its {n} {n === 1 ? what : `${what}s`}?
      </span>
      <button type="button" class="otp-secondary" onClick={end}>
        Yes, drop them
      </button>
      <button type="button" class="otp-secondary" onClick={() => setAsking(false)}>
        Keep the draft
      </button>
    </div>
  );
}

function PickStatus(props: { readonly draft: PracticeState }): JSX.Element {
  const { draft } = props;
  if (draft.complete) {
    return (
      <div class="otp-status otp-done" role="status">
        All {draft.totalPicks} picks are in. Your grade and season odds are on the panel's Report
        tab.
      </div>
    );
  }
  return (
    <div
      class={draft.yourTurn ? "otp-status otp-yours" : "otp-status"}
      role="status"
      data-testid="pick-line"
    >
      <strong>{pickLine(draft)}</strong>
      {draft.clock === null ? null : ` · pick ${draft.clock.pickNo} of ${draft.totalPicks}`}
    </div>
  );
}

export function HandBoard(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly onNew: () => void;
  readonly sender: Sender;
  readonly onGone: (status: number) => void;
  readonly keyForm?: ComponentChildren;
}): JSX.Element {
  const { api, draft, sender } = props;
  const entry = useEntry(api, draft, sender, props.onGone);
  const last = draft.recent[draft.recent.length - 1];
  const problem = sender.problem ?? entry.problem;
  return (
    <section class="otp-board otp-hand" aria-label="Enter the picks">
      <header class="otp-head">
        <h1>Enter the picks</h1>
        <EndDraft api={api} draft={draft} onEnded={props.onNew} />
      </header>
      <PickStatus draft={draft} />
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
      {draft.notes.map((note) => (
        <p class="otp-note" key={note}>
          {note}
        </p>
      ))}
      {props.keyForm}
      {draft.complete ? null : (
        <>
          <EnterBox entry={entry} busy={sender.busy} />
          <div class="otp-undo">
            <button
              type="button"
              class="otp-secondary"
              disabled={!draft.canUndo || sender.busy}
              onClick={entry.undo}
            >
              {last === undefined ? "Undo last pick" : `Undo ${last.name}`}
            </button>
            <button
              type="button"
              class="otp-secondary"
              disabled={sender.busy}
              onClick={entry.takeUnlisted}
            >
              Someone not on this list
            </button>
          </div>
          <PastePicks api={api} draft={draft} sender={sender} />
          <PlayerList
            players={entry.players}
            canPick={!sender.busy}
            action="Take"
            teams={draft.teams}
            onPick={entry.take}
          />
        </>
      )}
      <PicksSoFar draft={draft} />
    </section>
  );
}
