/**
 * The board of a draft the person enters by hand (the backup for a draft room the page
 * can't read): who is on the clock, a name box that stays ready, and the picks so far.
 *
 * Built for a hurry: the box is focused after every pick, Enter takes the first match
 * (the page says who that is before it is pressed), and a wrong pick is one press of
 * "Undo" away. The list of matches is there for a finger.
 */
import type { ComponentChildren, JSX, RefObject } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { PlayerList, Picks, type Sender } from "./Board";
import {
  makePick,
  playersLeft,
  undoPick,
  type Client,
  type PracticePlayer,
  type PracticeState,
} from "./load";

/** "4.07, Team 6": whose pick it is. */
export function pickLine(draft: PracticeState): string {
  const clock = draft.clock;
  if (clock === null) return "";
  const place = `${clock.round}.${String(clock.roundPick).padStart(2, "0")}`;
  return `${place}, ${draft.yourTurn ? "your pick" : (draft.clockTeam ?? "next team")}`;
}

function describe(player: PracticePlayer): string {
  return `${player.name} (${[player.position, player.nflTeam].filter(Boolean).join(", ")})`;
}

/** The players matching `query`, and which query they are for (so Enter never takes a
 * match of what was typed a moment ago). */
function useMatches(
  api: Client,
  draft: PracticeState,
  query: string,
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
  useEffect(() => {
    let live = true;
    void playersLeft(api, draft.draftId, query, null).then((answer) => {
      if (!live) return;
      if (answer.ok) {
        setFound({ players: answer.value, forQuery: query });
        setProblem(null);
      } else setProblem(answer.message);
    });
    return () => {
      live = false;
    };
  }, [api, draft.draftId, draft.picksMade, query]);
  return { players: found?.players ?? [], forQuery: found?.forQuery ?? null, problem };
}

/** What is typed, who it matches, and what pressing Enter does about it. */
function useEntry(
  api: Client,
  draft: PracticeState,
  sender: Sender,
): {
  readonly query: string;
  readonly setQuery: (query: string) => void;
  readonly input: RefObject<HTMLInputElement | null>;
  readonly players: readonly PracticePlayer[];
  readonly first: PracticePlayer | null;
  readonly looking: boolean;
  readonly problem: string | null;
  readonly take: (player: PracticePlayer) => void;
  readonly enter: () => void;
} {
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const wanted = useRef(false);
  const board = useRef("");
  const typed = query.trim();
  const { players, forQuery, problem } = useMatches(api, draft, typed);
  const ready = forQuery === typed;
  const first = ready && typed !== "" ? (players[0] ?? null) : null;
  const take = (player: PracticePlayer): void => {
    if (!sender.busy) sender.send(() => makePick(api, draft.draftId, player.playerId));
  };
  const nobody = "Nobody left matches that. Try part of the last name.";
  // The box is ready on arrival, and empty again after a pick or an undo (before the new
  // board is painted, so a key pressed right after it lands in the box).
  useLayoutEffect(() => {
    const now = `${draft.draftId}:${draft.picksMade}`;
    if (board.current !== "" && board.current !== now) {
      setQuery("");
      wanted.current = false;
    }
    board.current = now;
    input.current?.focus();
  }, [draft.picksMade, draft.draftId]);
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
    enter,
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
        onInput={(e) => setQuery(e.currentTarget.value)}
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
  readonly keyForm?: ComponentChildren;
}): JSX.Element {
  const { api, draft, sender } = props;
  const entry = useEntry(api, draft, sender);
  const last = draft.recent[draft.recent.length - 1];
  const problem = sender.problem ?? entry.problem;
  return (
    <section class="otp-board otp-hand" aria-label="Enter the picks">
      <header class="otp-head">
        <h1>Enter the picks</h1>
        <button type="button" class="otp-secondary" onClick={props.onNew}>
          New draft
        </button>
      </header>
      <PickStatus draft={draft} />
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
      {props.keyForm}
      {draft.complete ? null : (
        <>
          <EnterBox entry={entry} busy={sender.busy} />
          <div class="otp-undo">
            <button
              type="button"
              class="otp-secondary"
              disabled={!draft.canUndo || sender.busy}
              onClick={() => sender.send(() => undoPick(api, draft.draftId))}
            >
              {last === undefined ? "Undo last pick" : `Undo ${last.name}`}
            </button>
          </div>
          <PlayerList
            players={entry.players}
            canPick={!sender.busy}
            action="Take"
            onPick={entry.take}
          />
        </>
      )}
      <Picks title="Your team" picks={draft.mine} teams={draft.teams} />
      <Picks title="Latest picks" picks={[...draft.recent].reverse()} teams={draft.teams} />
    </section>
  );
}
