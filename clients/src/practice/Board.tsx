/** The practice page's board: who is on the clock, the players left, the picks made. */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { Pic } from "../ui/pics";
import { AuctionBox, MostField } from "./Auction";
import { Position } from "./Position";
import {
  dollars,
  makePick,
  nominate,
  playersLeft,
  type Answer,
  type Client,
  type PracticePick,
  type PracticePlayer,
  type PracticeState,
} from "./load";

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
const SEARCH_WAIT_MS = 250;
/** How long the list must hold still before its count is said (the last key typed). */
const SAY_COUNT_MS = 500;

/** Where focus goes when the person's Draft button is pressed and goes away (the page's
 * line saying whose turn it is), and the heading it goes to when a draft opens. */
export const TURN_ID = "otp-turn";
export const HEADING_ID = "otp-heading";

export function Status({ draft }: { readonly draft: PracticeState }): JSX.Element {
  if (draft.complete) {
    return (
      <div class="otp-status otp-done" role="status">
        Draft complete. Your grade and season odds are on the panel's Report tab.
      </div>
    );
  }
  // The panel's own line says whose turn it is and what to take, so the page's line is
  // not a second live region: it stays on the screen, and focus can be put on it.
  if (draft.auction !== null) {
    return (
      <div class="otp-status" {...turnProps}>
        Sale {draft.picksMade + 1} of {draft.totalPicks}
      </div>
    );
  }
  const clock = draft.clock;
  const where =
    clock === null ? "" : `Round ${clock.round}, pick ${clock.roundPick} (${clock.pickNo} overall)`;
  return draft.yourTurn ? (
    <div class="otp-status otp-yours" {...turnProps}>
      <strong>You're on the clock.</strong> {where}
    </div>
  ) : (
    <div class="otp-status" {...turnProps}>
      {draft.clockTeam ?? "Another team"} is picking. {where}
    </div>
  );
}

/** The turn line takes focus without being a tab stop; it is read as its own text. */
const turnProps = {
  id: TURN_ID,
  role: "group",
  "aria-labelledby": TURN_ID,
  tabIndex: -1,
} as const;

function usePlayers(
  api: Client,
  draft: PracticeState,
  query: string,
  position: string | null,
): [readonly PracticePlayer[], string | null] {
  const [players, setPlayers] = useState<readonly PracticePlayer[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    const timer = setTimeout(
      () => {
        void playersLeft(api, draft.draftId, query, position).then((answer) => {
          if (!live) return;
          if (answer.ok) {
            setPlayers(answer.value);
            setProblem(null);
          } else setProblem(answer.message);
        });
      },
      query === "" ? 0 : SEARCH_WAIT_MS,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [api, draft.draftId, draft.picksMade, query, position]);
  return [players, problem];
}

export function PlayerList(props: {
  readonly players: readonly PracticePlayer[];
  readonly canPick: boolean;
  readonly action: string;
  readonly onPick: (player: PracticePlayer) => void;
}): JSX.Element {
  if (props.players.length === 0) return <p class="otp-empty">Nobody left that matches.</p>;
  return (
    <ol class="otp-players" aria-label="Players left">
      {props.players.map((player) => (
        <li key={player.playerId}>
          <Pic
            player={{
              playerId: player.playerId,
              name: player.name,
              position: player.position,
              team: player.nflTeam,
            }}
          />
          <span class="otp-name">
            {player.name}
            <small>
              <Position position={player.position} />{" "}
              {[player.nflTeam, `Avg pick ${player.adp.toFixed(1)}`].filter(Boolean).join(" · ")}
            </small>
          </span>
          <button
            type="button"
            disabled={!props.canPick}
            onClick={() => props.onPick(player)}
            aria-label={`${props.action} ${player.name}`}
          >
            {props.action}
          </button>
        </li>
      ))}
    </ol>
  );
}

export function Picks(props: {
  readonly title: string;
  readonly picks: readonly PracticePick[];
  readonly teams: number;
}): JSX.Element | null {
  if (props.picks.length === 0) return null;
  return (
    <section class="otp-picks" aria-label={props.title}>
      <h2>{props.title}</h2>
      <ol>
        {props.picks.map((pick) => (
          <li key={pick.pickNo} class={pick.isYou ? "otp-me" : ""}>
            <span class="otp-no" title={`Pick ${pick.pickNo} overall`}>
              {pick.price === null
                ? `${pick.round}.${String(pick.pickNo - (pick.round - 1) * props.teams).padStart(2, "0")}`
                : `$${pick.price}`}
            </span>
            <Pic
              player={{
                playerId: pick.playerId ?? "",
                name: pick.name,
                position: pick.position,
                team: pick.nflTeam ?? null,
              }}
              size="s"
            />
            <span class="otp-name">
              {pick.name}
              <small>
                <Position position={pick.position} /> {pick.team}
              </small>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** The person's team and the latest picks: under the players on a phone, a column of their
 * own on a computer. */
export function PicksSoFar({ draft }: { readonly draft: PracticeState }): JSX.Element {
  return (
    // On a computer this column scrolls by itself, so the keyboard must be able to reach it.
    <div class="otp-side" role="group" aria-label="Your team and the latest picks" tabIndex={0}>
      <Picks title="Your team" picks={draft.mine} teams={draft.teams} />
      <Picks title="Latest picks" picks={[...draft.recent].reverse()} teams={draft.teams} />
    </div>
  );
}

/** Sends a pick or a nomination and says what came of it. One of these serves the board
 * and the button under the panel, so the two never send at once. */
export interface Sender {
  readonly busy: boolean;
  readonly problem: string | null;
  readonly setProblem: (problem: string | null) => void;
  /** Sends the call; a successful answer's draft goes to the page. When it fails,
   * `recover` may answer with the draft as it now stands (shown with the problem). */
  readonly send: (
    call: () => Promise<Answer<PracticeState>>,
    recover?: (failed: Failure) => Promise<PracticeState | null> | PracticeState | null,
  ) => void;
}

export type Failure = { readonly status: number; readonly message: string };

export function useSender(
  api: Client,
  onChange: (draft: PracticeState) => void,
  onRefused?: (status: number) => void,
): Sender {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // A message from before a new key no longer holds.
  useEffect(() => setProblem(null), [api]);
  const send: Sender["send"] = (call, recover) => {
    setBusy(true);
    setProblem(null);
    void call().then(async (answer) => {
      if (answer.ok) {
        setBusy(false);
        onChange(answer.value);
        return;
      }
      const fresh = recover === undefined ? null : await recover(answer);
      setBusy(false);
      if (fresh !== null) onChange(fresh);
      setProblem(answer.message);
      onRefused?.(answer.status);
    });
  };
  return { busy, problem, setProblem, send };
}

/** Drafting a player in a snake draft, or putting him up in an auction (at the most
 * the person typed). */
function usePick(
  api: Client,
  draft: PracticeState,
  sender: Sender,
): {
  readonly most: string;
  readonly setMost: (most: string) => void;
  readonly pick: (player: PracticePlayer) => void;
} {
  const [most, setMost] = useState("");
  const { setProblem, send } = sender;
  // A pick that went through starts the next one with an empty amount.
  useEffect(() => setMost(""), [draft.picksMade]);
  const pick = (player: PracticePlayer): void => {
    const auction = draft.auction;
    if (auction === null) {
      send(() => makePick(api, draft.draftId, player.playerId));
      return;
    }
    const amount = dollars(most, auction.maxBid);
    if (amount === null || amount < 1) {
      setProblem(`First say the most you'll pay: $1 to $${auction.maxBid}.`);
      return;
    }
    send(() => nominate(api, draft.draftId, player.playerId, amount));
  };
  return { most, setMost, pick };
}

/** What the list now holds, in words for a screen reader: said once, 500 ms after the list
 * stopped changing, and only after the person searched or chose a position (not after each
 * pick, when the list changes by itself). */
export function useCountSaid(players: readonly PracticePlayer[]): readonly [string, () => void] {
  const [said, setSaid] = useState("");
  const wanted = useRef(false);
  useEffect(() => {
    if (!wanted.current) return undefined;
    const timer = setTimeout(() => {
      wanted.current = false;
      const n = players.length;
      setSaid(n === 0 ? "No players" : n === 1 ? "1 player" : `${n} players`);
    }, SAY_COUNT_MS);
    return () => clearTimeout(timer);
  }, [players]);
  return [said, () => (wanted.current = true)];
}

/** The search box and the position chips above the list of players left. */
function Filters(props: {
  readonly query: string;
  readonly position: string | null;
  readonly said: string;
  readonly onQuery: (query: string) => void;
  readonly onPosition: (position: string | null) => void;
}): JSX.Element {
  return (
    <div class="otp-filters">
      <input
        type="search"
        value={props.query}
        placeholder="Search players"
        aria-label="Search players"
        onInput={(e) => props.onQuery(e.currentTarget.value)}
        autocomplete="off"
        spellcheck={false}
      />
      <p class="otp-sr" role="status">
        {props.said}
      </p>
      <div class="ot-chips" role="group" aria-label="Position">
        {[null, ...POSITIONS].map((p) => (
          <button
            type="button"
            key={p ?? "all"}
            aria-pressed={props.position === p}
            onClick={() => props.onPosition(p)}
          >
            {p ?? "All"}
          </button>
        ))}
      </div>
    </div>
  );
}

/** "New draft": at once when nothing of the person's is on the board (or the draft is
 * finished, its team and grade already seen). Otherwise it asks first: the page forgets the
 * draft, so the players (and in an auction the money) are lost with one tap. */
function NewDraft(props: {
  readonly draft: PracticeState;
  readonly onNew: () => void;
}): JSX.Element {
  const { draft } = props;
  const [asking, setAsking] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const question = useRef<HTMLDivElement>(null);
  const was = useRef(false);
  // Opening the question moves focus to it; closing it (Stay, Escape) gives focus back.
  useLayoutEffect(() => {
    if (asking) question.current?.focus();
    else if (was.current) button.current?.focus();
    was.current = asking;
  }, [asking]);
  const count = draft.mine.length;
  const plain = (
    <button
      type="button"
      class="otp-secondary"
      ref={button}
      onClick={count === 0 || draft.complete ? props.onNew : () => setAsking(true)}
    >
      New draft
    </button>
  );
  if (!asking) return plain;
  const auction = draft.auction;
  const what = auction === null ? "draft" : "auction";
  return (
    <div
      class="otp-confirm"
      role="group"
      aria-labelledby="otp-leave-text"
      tabIndex={-1}
      ref={question}
      onKeyDown={(event) => {
        if (event.key === "Escape") setAsking(false);
      }}
    >
      <span id="otp-leave-text">
        <strong>Leave this {what}?</strong> Your {count} {count === 1 ? "player" : "players"}
        {auction === null ? "" : ` and $${auction.budgetLeft} left`}{" "}
        {count === 1 && auction === null ? "is" : "are"} lost.
      </span>
      <button type="button" class="otp-secondary" onClick={props.onNew}>
        Yes, leave
      </button>
      <button type="button" class="otp-secondary" onClick={() => setAsking(false)}>
        Stay
      </button>
    </div>
  );
}

export function Board(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly onChange: (draft: PracticeState) => void;
  readonly onNew: () => void;
  /** The server no longer has the draft (a bid came back 404). */
  readonly onGone?: (status: number) => void;
  readonly sender: Sender;
  /** Shown under the messages once the server has refused a request. */
  readonly keyForm?: ComponentChildren;
}): JSX.Element {
  const { api, draft } = props;
  const [query, setQuery] = useState("");
  const [position, setPosition] = useState<string | null>(null);
  const [players, listProblem] = usePlayers(api, draft, query, position);
  const [said, wantCount] = useCountSaid(players);
  const { busy, problem } = props.sender;
  const { most, setMost, pick } = usePick(api, draft, props.sender);
  const auction = draft.auction;
  const canPick = (auction === null ? draft.yourTurn : auction.phase === "nominate") && !busy;
  return (
    <section class="otp-board" aria-label="Practice draft">
      <header class="otp-head">
        <h1 id={HEADING_ID} tabIndex={-1}>
          Practice draft
        </h1>
        <NewDraft draft={draft} onNew={props.onNew} />
      </header>
      <Status draft={draft} />
      {auction === null || draft.complete ? null : (
        <AuctionBox
          api={api}
          draft={draft}
          auction={auction}
          onChange={props.onChange}
          {...(props.onGone === undefined ? {} : { onGone: props.onGone })}
        />
      )}
      {draft.notes.map((note) => (
        <p class="otp-note" key={note}>
          {note}
        </p>
      ))}
      {problem === null && listProblem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem ?? listProblem}
        </div>
      )}
      {props.keyForm}
      {draft.complete ? null : (
        <>
          {auction?.phase === "nominate" ? (
            <MostField value={most} most={auction.maxBid} onInput={setMost} />
          ) : null}
          <Filters
            query={query}
            position={position}
            said={said}
            onQuery={(next) => {
              wantCount();
              setQuery(next);
            }}
            onPosition={(next) => {
              wantCount();
              setPosition(next);
            }}
          />
          <PlayerList
            players={players}
            canPick={canPick}
            action={auction === null ? "Draft" : "Put up"}
            onPick={pick}
          />
        </>
      )}
      <PicksSoFar draft={draft} />
    </section>
  );
}
