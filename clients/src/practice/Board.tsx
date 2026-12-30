/** The practice page's board: who is on the clock, the players left, the picks made. */
import type { ComponentChildren, JSX } from "preact";
import { PicksCredit } from "../site/PicksCredit";
import { roundPick } from "../core/round-pick";
import { Tap, type TapPlayer } from "../player/Tap";
import { tappedPick } from "../player/draft-players";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import { About } from "../site/About";
import { PutUpFirst } from "./Auction";
import { Cells, ColumnHead, useBye, type Columns } from "./Wide";
import { DraftBoard } from "./DraftBoard";
import { browserStore } from "../site/browser-store";
import { pickedAt } from "./past-list";
import { Position } from "./Position";
import type { Sender } from "./sender";
import type { Session } from "./session";

// The sender is the page's, there before a draft is: its own small file, so this one can
// load later.
export { useSender, type Failure, type Sender } from "./sender";
import {
  dollars,
  nominate,
  playersLeft,
  undoPick,
  type Client,
  type PracticePick,
  type PracticePlayer,
  type PracticeState,
} from "./load";
import { bareId } from "../core/player-id";
import { withComing, type AsShown } from "./as-shown";
import { pickOnce } from "./time-out";
import type { DraftSnapshot } from "../core/api.gen";
import { HEADING_ID, TURN_ID, usePlaceKept, useQuestion } from "./place";

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"] as const;
const SEARCH_WAIT_MS = 250;
/** How long the list must hold still before its count is said (the last key typed). */
const SAY_COUNT_MS = 500;

export function Status({ draft }: { readonly draft: PracticeState }): JSX.Element {
  if (draft.complete) {
    return (
      <div class="otp-status otp-done" role="status" id={TURN_ID} tabIndex={-1}>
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
  /** Not asked for again while the draft is being finished for the person. */
  still: boolean,
): [readonly PracticePlayer[], string | null, "ffc" | undefined] {
  const [from, setFrom] = useState<"ffc">();
  const [players, setPlayers] = useState<readonly PracticePlayer[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    if (still) return undefined;
    let live = true;
    const timer = setTimeout(
      () => {
        void playersLeft(api, draft.draftId, query, position).then((answer) => {
          if (!live) return;
          if (answer.ok) {
            setPlayers(answer.value);
            setFrom(answer.picksFrom);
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
  }, [api, draft.draftId, draft.picksMade, query, position, still]);
  return [players, problem, from];
}

function usualPick(adp: number | null, teams: number | undefined): string | null {
  if (adp === null) return null;
  return teams === undefined ? `Avg pick ${adp.toFixed(1)}` : `Pick ${roundPick(adp, teams)}`;
}

/** A player still free, with the usual pick the row already says. */
function listed(player: PracticePlayer, teams: number | undefined): TapPlayer {
  const { adp } = player;
  const usual = adp === null ? null : teams === undefined ? adp.toFixed(1) : roundPick(adp, teams);
  return {
    playerId: player.playerId,
    name: player.name,
    position: player.position,
    team: player.nflTeam,
    facts: {
      tiles:
        usual === null
          ? []
          : [{ name: teams === undefined ? "Avg pick" : "Usual pick", value: usual }],
    },
  };
}

export function PlayerList(props: {
  readonly players: readonly PracticePlayer[];
  readonly canPick: boolean;
  readonly action: string;
  readonly onPick: (player: PracticePlayer) => void;
  /** A snake draft's teams, for the usual pick as round and pick; an auction has none. */
  readonly teams?: number | undefined;
  /** A wide list's extra columns; left out where a row has no room for buttons of its own. */
  readonly columns?: Columns | undefined;
}): JSX.Element {
  const { columns } = props;
  const byeFor = useBye(columns);
  if (props.players.length === 0) return <p class="otp-empty">Nobody left that matches.</p>;
  const list = (
    // With no button in it to stop at, the list itself takes the keyboard, so it can be scrolled.
    <ol class="otp-players" aria-label="Players left" tabIndex={props.canPick ? undefined : 0}>
      {props.players.map((player) => (
        <li key={player.playerId}>
          <Tap alone player={listed(player, props.teams)} />
          <span class="otp-name">
            {player.name}
            <small>
              <Position position={player.position} />{" "}
              {[player.nflTeam, usualPick(player.adp, props.teams)].filter(Boolean).join(" · ")}
              {byeFor(player.nflTeam) === null ? null : (
                <span class="otp-bye-line"> · Bye {byeFor(player.nflTeam)}</span>
              )}
            </small>
          </span>
          {columns === undefined ? null : (
            <Cells columns={columns} player={player} bye={byeFor(player.nflTeam)} />
          )}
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
  if (columns === undefined) return list;
  return (
    <div class="otp-wide">
      <ColumnHead columns={columns} />
      {list}
    </div>
  );
}

export function Picks(props: {
  readonly title: string;
  readonly picks: readonly PracticePick[];
  readonly teams: number;
  /** Everyone here is on the person's own team: the NFL team is said, not "You". */
  readonly own?: boolean;
}): JSX.Element | null {
  if (props.picks.length === 0) return null;
  return (
    <section class="otp-picks" aria-label={props.title}>
      <h2>{props.title}</h2>
      <ol>
        {props.picks.map((pick) => (
          <li key={pick.pickNo} class={pick.isYou ? "otp-me ot-taps" : "ot-taps"}>
            <span class="otp-no" title={`Pick ${pick.pickNo} overall`}>
              {pickedAt(pick, props.teams)}
            </span>
            <Tap player={tappedPick(pick, props.teams)} size="s" />
            <span class="otp-name">
              {pick.name}
              <small>
                <Position position={pick.position} />{" "}
                {props.own === true ? pick.nflTeam : pick.team}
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
export function PicksSoFar(props: {
  readonly draft: PracticeState;
  /** False: the whole board is shown beside it, the latest picks too. */
  readonly latest?: boolean;
}): JSX.Element {
  const { draft } = props;
  return (
    // On a computer this column scrolls by itself, so the keyboard must be able to reach it.
    <div class="otp-side" role="group" aria-label="Your team and the latest picks" tabIndex={0}>
      <Picks title="Your team" picks={draft.mine} teams={draft.teams} own />
      {props.latest === false ? null : (
        <Picks
          title={draft.auction === null ? "Latest picks" : "Latest sales"}
          picks={[...draft.recent].reverse()}
          teams={draft.teams}
        />
      )}
    </div>
  );
}

/** Sends a pick or a nomination and says what came of it. One of these serves the board
 * and the button under the panel, so the two never send at once. */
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
      send(() => pickOnce(api, draft, player.playerId));
      return;
    }
    const amount = dollars(most, auction.maxBid);
    if (amount === null || amount < 1) {
      setProblem(`First say the most you'll pay: $1 to $${auction.maxBid}.`);
      // From down in the long list, the message and the box are out of sight.
      document.querySelector<HTMLElement>(".otp-putup input")?.focus();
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

/** "New draft": at once when nothing of the person's is on the board. Otherwise it asks first: the page forgets the
 * draft, so the players (and in an auction the money) are lost with one tap. */
function NewDraft(props: {
  readonly draft: PracticeState;
  readonly onNew: () => void;
}): JSX.Element | null {
  const { draft } = props;
  const { asking, ask, stay, button, box } = useQuestion();
  // A finished draft has the site's menu again: the form is there.
  if (draft.complete) return null;
  const count = draft.mine.length;
  const plain = (
    <button
      type="button"
      class="otp-secondary"
      ref={button}
      onClick={count === 0 ? props.onNew : ask}
    >
      New draft
    </button>
  );
  if (!asking) return plain;
  const auction = draft.auction;
  const what = auction === null ? "draft" : "auction";
  return (
    <div {...box} aria-labelledby="otp-leave-text">
      <span id="otp-leave-text">
        <strong>Leave this {what}?</strong> Your {count} {count === 1 ? "player" : "players"}
        {auction === null ? "" : ` and $${auction.budgetLeft} left`}{" "}
        {count === 1 && auction === null ? "is" : "are"} lost.
      </span>
      <button type="button" class="otp-secondary" onClick={props.onNew}>
        Yes, leave
      </button>
      <button type="button" class="otp-secondary" onClick={stay}>
        Stay
      </button>
    </div>
  );
}

/** Takes the person's own last pick back (and the picks after it): one tap, and Draft puts
 * him back. The server says when there is one to take back; an auction never has. */
function UndoMine(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly sender: Sender;
  readonly waiting: boolean;
  readonly onDone: (name: string) => void;
}): JSX.Element | null {
  const { api, draft, sender } = props;
  const last = draft.mine.at(-1);
  if (!draft.canUndo || last === undefined) return null;
  const undo = (): void => {
    sender.send(async () => {
      const answer = await undoPick(api, draft.draftId, draft.picksMade);
      if (answer.ok) props.onDone(last.name);
      return answer;
    });
    // The button waits, and may go away: focus stays on whose turn it is.
    document.getElementById(TURN_ID)?.focus();
  };
  return (
    <button
      type="button"
      class="otp-secondary otp-undo-mine"
      aria-label={`Undo your pick of ${last.name}`}
      disabled={sender.busy || props.waiting}
      onClick={undo}
    >
      Undo
    </button>
  );
}

/** What the toolbar's buttons are doing, or did. */
function toolbarNote(auto: Session["auto"], draft: PracticeState, undone: string | null): string {
  if (auto.mode === "skip")
    return "Passing until a player should go for no more than he is worth to you.";
  if (auto.on) return "Taking your top pick each turn until the draft is over.";
  if (undone !== null)
    return `${undone} is back on the board. The other teams may pick differently this time.`;
  const passed = auto.skipped === null ? 0 : auto.skipped.to - auto.skipped.from;
  if (passed === 0 || auto.skipped?.to !== draft.picksMade) return "";
  const up = draft.auction?.block?.name;
  const now = up === undefined ? "It is your turn to put a player up." : `${up} is within reach.`;
  return `Passed on ${passed} ${passed === 1 ? "player" : "players"}. ${now}`;
}

/** The players left or the whole board, and "Finish for me". */
function Toolbar(props: {
  readonly whole: boolean;
  readonly onWhole: (whole: boolean) => void;
  readonly draft: PracticeState;
  readonly session: Session;
  /** Whom the person took back, until the next pick. */
  readonly undone: string | null;
}): JSX.Element {
  const { whole, draft, undone } = props;
  const { auto, alone } = props.session;
  const skips = draft.auction?.phase === "bid" && !auto.on;
  return (
    <div class="otp-tools">
      <div class="ot-seg" role="group" aria-label="Show">
        <button type="button" aria-pressed={!whole} onClick={() => props.onWhole(false)}>
          Players
        </button>
        <button type="button" aria-pressed={whole} onClick={() => props.onWhole(true)}>
          Draft board
        </button>
      </div>
      <div class="otp-tools-more">
        {skips ? (
          <button type="button" class="otp-secondary" onClick={auto.skip}>
            Skip ahead
          </button>
        ) : null}
        {alone.can && !alone.on ? (
          <button
            type="button"
            class="otp-secondary"
            onClick={() => {
              alone.set(true);
              // This button goes away: focus stays on whose turn it is.
              document.getElementById(TURN_ID)?.focus({ preventScroll: true });
              // On a phone the page above gets far shorter: show what stands there now.
              requestAnimationFrame(() =>
                document.querySelector(".otp-covered")?.scrollIntoView({ block: "nearest" }),
              );
            }}
          >
            Hide advice
          </button>
        ) : null}
        <button
          type="button"
          class="otp-secondary"
          onClick={() => {
            if (auto.on) {
              auto.stop(null);
              return;
            }
            // An auction takes minutes and the list is not read meanwhile: show the board filling.
            if (draft.auction !== null) props.onWhole(true);
            auto.start();
          }}
        >
          {auto.on ? "Stop" : "Finish for me"}
        </button>
      </div>
      <p class="otp-note" role="status">
        {toolbarNote(auto, draft, undone)}
      </p>
      {/* Not a live region: it changes with every sale. */}
      {auto.mode === "finish" && draft.auction !== null ? (
        <p class="otp-note">
          {draft.picksMade} of {draft.totalPicks} players sold. An auction takes a few minutes.
        </p>
      ) : null}
    </div>
  );
}

/** The list of players left: what was searched for, and the pick. Held by the board, so a
 * look at the draft board loses nothing typed. */
function useList(
  api: Client,
  draft: PracticeState,
  sender: Sender,
  still: boolean,
  rolling: AsShown | null,
) {
  const [query, setQuery] = useState("");
  const [position, setPosition] = useState<string | null>(null);
  const [left, problem, picksFrom] = usePlayers(api, draft, query, position, still);
  // Everyone the list has had, for the ones whose pick is still to be shown.
  const known = useRef(new Map<string, PracticePlayer>());
  const players = useMemo(() => {
    for (const player of left) known.current.set(player.playerId, player);
    if (rolling === null) return left;
    // The list may still be the one from before the person's pick.
    const gone = new Set([...rolling.draft.recent, ...rolling.draft.mine].map((p) => p.playerId));
    const free = left.filter((p) => !gone.has(p.playerId));
    return withComing(free, rolling.coming, known.current, { query, position });
  }, [left, rolling]);
  const [said, wantCount] = useCountSaid(players);
  const filters = {
    query,
    position,
    said,
    onQuery: (next: string): void => {
      wantCount();
      setQuery(next);
    },
    onPosition: (next: string | null): void => {
      wantCount();
      setPosition(next);
    },
  };
  return { players, problem, picksFrom, filters, ...usePick(api, draft, sender) };
}

function PlayersLeft(props: {
  readonly draft: PracticeState;
  readonly list: ReturnType<typeof useList>;
  readonly busy: boolean;
  /** "Finish for me" is on: the list is not read again until it stops, so whoever the
   * panel's board (`snapshot`) has as taken since is left out here. */
  readonly still: boolean;
  readonly snapshot: DraftSnapshot | null;
  readonly columns: Columns;
}): JSX.Element {
  const { draft, list } = props;
  const taken = new Set(
    props.still ? (props.snapshot?.picks ?? []).map((p) => bareId(p.player.platformId)) : [],
  );
  const players = list.players.filter((p) => !taken.has(bareId(p.playerId)));
  const { auction } = draft;
  const canPick = auction === null ? draft.yourTurn : auction.phase === "nominate";
  return (
    <>
      {auction?.phase === "nominate" ? (
        <PutUpFirst most={list.most} maxBid={auction.maxBid} onMost={list.setMost} />
      ) : null}
      <Filters {...list.filters} />
      {props.still && players.length === 0 ? (
        <p class="otp-empty">The players left show here again after you press Stop.</p>
      ) : (
        <PlayerList
          players={players}
          canPick={canPick && !props.busy}
          action={auction === null ? "Draft" : "Put up"}
          teams={auction === null ? draft.teams : undefined}
          columns={props.columns}
          onPick={list.pick}
        />
      )}
      <PicksCredit from={list.picksFrom} class="otp-note" />
    </>
  );
}

/** The server's note as a sentence of its own ("no past drafts were found"). */
const sentence = (note: string): string =>
  `${note.charAt(0).toUpperCase()}${note.slice(1)}${/[.!?]$/.test(note) ? "" : "."}`;

/** What the server says about how this draft was set up: on the page until the person's
 * first pick, then folded under "How this works". */
function SetupNotes(props: {
  readonly draft: PracticeState;
  readonly atStart?: boolean;
}): JSX.Element | null {
  const { notes, mine } = props.draft;
  if ((mine.length === 0) !== (props.atStart === true) || notes.length === 0) return null;
  const lines = notes.map((note) => (
    <p class="otp-note" key={note}>
      {sentence(note)}
    </p>
  ));
  return props.atStart === true ? <>{lines}</> : <About label="How this works">{lines}</About>;
}

function useColumns(draft: PracticeState, session: Session, rolling: boolean): Columns {
  const { snapshot } = session.told;
  // The next chances are advice for the person's turn: while the other teams' picks are
  // still being shown, the last ones stay (dimmed).
  const seen = useRef(session.told.chances ?? null);
  if (!rolling) seen.current = session.told.chances ?? null;
  const chances = seen.current;
  const hidden = draft.auction !== null || session.alone.on;
  return {
    season: snapshot?.context?.season ?? null,
    chances: hidden ? null : chances,
    stale: chances !== null && chances.picksMade !== draft.picksMade,
  };
}

export function Board(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly onNew: () => void;
  readonly sender: Sender;
  readonly session: Session;
  /** The draft as far as it is shown while the other teams pick one at a time. */
  readonly rolling?: AsShown | null;
  /** Shown under the messages once the server has refused a request. */
  readonly keyForm?: ComponentChildren;
}): JSX.Element {
  const { api, session, rolling = null } = props;
  const { auto } = session;
  // What is drawn; what is sent and asked for goes by the server's own board.
  const draft = rolling?.draft ?? props.draft;
  const snapshot = rolling === null ? session.told.snapshot : rolling.snapshot;
  const [whole, setWhole] = useState(false);
  const [undone, setUndone] = useState<{ name: string; at: number } | null>(null);
  const list = useList(api, props.draft, props.sender, auto.on || draft.complete, rolling);
  const problem = props.sender.problem ?? list.problem;
  const columns = useColumns(draft, session, rolling !== null);
  const pressed = usePlaceKept(props.draft, props.sender.busy);
  return (
    <section class="otp-board" aria-label="Practice draft" onClickCapture={pressed}>
      <header class="otp-head">
        <h1 id={HEADING_ID} tabIndex={-1}>
          Practice draft
        </h1>
        <div class="otp-head-buttons">
          <UndoMine
            api={api}
            draft={props.draft}
            sender={props.sender}
            waiting={auto.on}
            onDone={(name) => setUndone({ name, at: draft.mine.length - 1 })}
          />
          <NewDraft draft={draft} onNew={props.onNew} />
        </div>
      </header>
      <Status draft={draft} />
      <SetupNotes draft={draft} atStart />
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
      {props.keyForm}
      {draft.complete ? null : (
        <Toolbar
          whole={whole}
          onWhole={setWhole}
          draft={draft}
          session={session}
          undone={undone?.at === draft.mine.length ? undone.name : null}
        />
      )}
      {whole || draft.complete ? (
        <DraftBoard
          draft={draft}
          snapshot={snapshot}
          guessing={{
            report: session.told.odds ?? null,
            server: { serverUrl: api.baseUrl, token: api.token, fetch: api.fetch },
            storage: browserStore(),
          }}
        />
      ) : (
        <PlayersLeft
          draft={draft}
          list={list}
          busy={props.sender.busy || auto.on}
          still={auto.on}
          snapshot={snapshot}
          columns={columns}
        />
      )}
      <PicksSoFar draft={draft} latest={!draft.complete} />
      <SetupNotes draft={draft} />
    </section>
  );
}
