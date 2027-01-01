/**
 * The draft of a past year: who is left, the person's team and the whole board. No advice
 * and no hint of how the year went: a player's row says only what was known that August,
 * and his page doesn't open from here.
 */
import type { JSX, RefObject } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { DraftPick, PastYearBoard, PastYearPlayer, Position } from "../core/api.gen";
import { PicksCredit } from "../site/PicksCredit";
import { DraftGrid } from "../ui/DraftBoard";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { asPic } from "./face";
import { seatAt, type Taken } from "./rules";
import { SCORING_WORDS, teamName } from "./words";

const POSITIONS = ["QB", "RB", "WR", "TE"] as const;
/** As many rows as a person looks through before they type a name. */
const FIRST_ROWS = 40;
const SPOTS = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "FLEX"] as const;

export interface DraftProps {
  readonly board: PastYearBoard;
  readonly taken: readonly Taken[];
  readonly onPick: (at: number) => void;
  readonly onUndo: () => void;
  readonly onDone: () => void;
  readonly title: RefObject<HTMLHeadingElement | null>;
}

type View = "players" | "team" | "board";
const VIEWS: readonly (readonly [View, string])[] = [
  ["players", "Players"],
  ["team", "My team"],
  ["board", "Board"],
];

export function Draft(props: DraftProps): JSX.Element {
  const { board, taken } = props;
  const [view, setView] = useState<View>("players");
  const mine = taken.filter((t) => t.seat === board.seat).map((t) => t.at);
  const over = mine.length === board.rounds;
  // A finished draft is about the team, not about who is left.
  useEffect(() => setView(over ? "team" : "players"), [over]);
  return (
    <div class="otpy-draft" data-view={view}>
      <Now {...props} mine={mine.length} over={over} />
      <div class="ot-seg otpy-views" role="group" aria-label="Show">
        {VIEWS.map(([id, words]) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>
            {words}
          </button>
        ))}
      </div>
      <Players {...props} over={over} />
      <MyTeam board={board} mine={mine} />
      {/* Drawn anew when it comes into view: it opens on the person's own column. */}
      <Board key={String(view === "board")} board={board} taken={taken} />
      <PicksCredit from="ffc" class="otpy-note" />
    </div>
  );
}

/** Where the draft is, and who went since the person's last pick. */
function Now(props: DraftProps & { readonly mine: number; readonly over: boolean }): JSX.Element {
  const { board, taken, over } = props;
  const next = taken.length + 1;
  const own = taken.filter((t) => t.seat === board.seat).at(-1)?.no ?? 0;
  const since = taken.slice(own).map((t) => board.players[t.at]?.name ?? "");
  const last = since.slice(-6);
  const year = board.year === null ? "Surprise year" : String(board.year);
  return (
    <section class="ots-card otpy-now">
      <p class="otpy-note">
        {year} · {SCORING_WORDS[board.scoring]} · {board.teams} teams · you pick from spot{" "}
        {board.seat}
      </p>
      <h2 ref={props.title} tabIndex={-1} aria-live="polite">
        {over
          ? "Your team is drafted"
          : `Your pick, round ${Math.ceil(next / board.teams)} (${next} overall)`}
      </h2>
      {!over && last.length > 0 && (
        <p class="otpy-since">
          {own === 0
            ? "Gone so far"
            : since.length > last.length
              ? "Last to go"
              : "Gone since your last pick"}
          : {last.join(", ")}
        </p>
      )}
      <div class="otpy-buttons">
        {over && (
          <button type="button" class="ot-btn" data-kind="primary" onClick={props.onDone}>
            Play the season
          </button>
        )}
        {props.mine > 0 && (
          <button
            type="button"
            class="ot-btn"
            onClick={() => {
              // With the last one taken back the button goes away: on from whose pick it is.
              if (props.mine === 1) props.title.current?.focus();
              props.onUndo();
            }}
          >
            Undo my last pick
          </button>
        )}
      </div>
    </section>
  );
}

function Players(props: DraftProps & { readonly over: boolean }): JSX.Element {
  const { board, taken, over, title } = props;
  const [position, setPosition] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const gone = useMemo(() => new Set(taken.map((t) => t.at)), [taken]);
  const wanted = typed.trim().toLowerCase();
  const left = board.players
    .map((player, at) => ({ player, at }))
    .filter(
      ({ player, at }) =>
        !gone.has(at) &&
        (position === null || player.position === position) &&
        player.name.toLowerCase().includes(wanted),
    );
  const shown = all ? left : left.slice(0, FIRST_ROWS);
  const pick = (at: number, byKey: boolean): void => {
    setOpen(null);
    setTyped("");
    props.onPick(at);
    // The row goes away under the keyboard: on from whose pick it is now.
    if (byKey) title.current?.focus();
  };
  return (
    <section class="ots-card otpy-players" aria-label="Players left">
      <div class="otpy-find">
        <input
          type="search"
          aria-label="Find a player"
          placeholder="Find a player"
          autocomplete="off"
          value={typed}
          onInput={(e) => setTyped(e.currentTarget.value)}
        />
        <div class="ot-chips" role="group" aria-label="Position">
          {[null, ...POSITIONS].map((p) => (
            <button
              key={p ?? "all"}
              type="button"
              aria-pressed={position === p}
              onClick={() => setPosition(p)}
            >
              {p ?? "All"}
            </button>
          ))}
        </div>
      </div>
      {left.length === 0 && (
        <p class="otpy-note" role="status">
          Nobody left by that name.
        </p>
      )}
      <ul class="otpy-list">
        {shown.map(({ player, at }) => (
          <Row
            key={player.id}
            player={player}
            open={open === at}
            onOpen={() => setOpen(open === at ? null : at)}
            onPick={over ? null : (byKey) => pick(at, byKey)}
          />
        ))}
      </ul>
      {shown.length < left.length && (
        <button type="button" class="ot-btn" onClick={() => setAll(true)}>
          Show all {left.length}
        </button>
      )}
    </section>
  );
}

function Row(props: {
  readonly player: PastYearPlayer;
  readonly open: boolean;
  readonly onOpen: () => void;
  readonly onPick: ((byKey: boolean) => void) | null;
}): JSX.Element {
  const { player, open, onPick } = props;
  return (
    <li data-open={open || undefined}>
      <button type="button" class="otpy-who" aria-expanded={open} onClick={props.onOpen}>
        <PlayerCell
          player={asPic(player)}
          source="sleeper"
          more={player.bye === null ? undefined : <span>bye {player.bye}</span>}
        />
        <span class="otpy-usual">
          <b>{player.pick.toFixed(1)}</b>
          <span>avg pick</span>
        </span>
      </button>
      {onPick !== null && (
        <button
          type="button"
          class="ot-btn"
          aria-label={`Draft ${player.name}`}
          onClick={(e) => onPick(e.detail === 0)}
        >
          Draft
        </button>
      )}
      {open && (
        <dl class="otpy-facts">
          <Fact name="Position" value={player.position} />
          <Fact name="Team that year" value={player.club ?? "None"} />
          <Fact name="Bye" value={player.bye === null ? "None" : `Week ${player.bye}`} />
          <Fact name="Average pick" value={player.pick.toFixed(1)} />
        </dl>
      )}
    </li>
  );
}

function Fact(props: { readonly name: string; readonly value: string }): JSX.Element {
  return (
    <div>
      <dt>{props.name}</dt>
      <dd>{props.value}</dd>
    </div>
  );
}

/** The person's picks in their spots: the first who fits, then flex, then the bench. */
export function spotsOf(
  positions: readonly string[],
  rounds: number,
): readonly (readonly [string, number | null])[] {
  const left = positions.map((_, i) => i);
  const spots = [...SPOTS, ...Array.from({ length: rounds - SPOTS.length }, () => "Bench")];
  return spots.map((spot) => {
    const found = left.findIndex((i) => {
      const position = positions[i] ?? "";
      if (spot === "Bench") return true;
      return spot === "FLEX" ? position !== "QB" : position === spot;
    });
    const at = left[found];
    if (at === undefined) return [spot, null] as const;
    left.splice(found, 1);
    return [spot, at] as const;
  });
}

function MyTeam(props: {
  readonly board: PastYearBoard;
  readonly mine: readonly number[];
}): JSX.Element {
  const { board, mine } = props;
  const men = mine.flatMap((at) => board.players[at] ?? []);
  const spots = spotsOf(
    men.map((m) => m.position),
    board.rounds,
  );
  return (
    <section class="ots-card otpy-team">
      <h2>My team</h2>
      <ul>
        {spots.map(([spot, at], i) => {
          const man = at === null ? undefined : men[at];
          return (
            <li key={i}>
              <span class="otpy-spot">{spot}</span>
              {man === undefined ? (
                <span class="otpy-empty">Empty</span>
              ) : (
                <>
                  <span class="otpy-man">
                    <PlayerPic player={asPic(man)} source="sleeper" size="s" />
                    <b>{man.name}</b>
                  </span>
                  <span class="otpy-bye">{man.bye === null ? "" : `bye ${man.bye}`}</span>
                </>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** A pick as the shared board draws it. */
function asPick(board: PastYearBoard, { no, round, seat, at }: Taken): DraftPick | null {
  const player = board.players[at];
  if (player === undefined) return null;
  return {
    accountRecorded: null,
    auctionAmount: null,
    draftId: board.seed,
    draftSlot: seat,
    isKeeper: false,
    manager: {
      displayName: null,
      division: null,
      draftSlot: seat,
      hasAccount: null,
      platformId: String(seat),
      teamName: null,
      userId: null,
    },
    observedAt: "",
    pickNo: no,
    pickedAt: null,
    pickedByUserId: null,
    platform: "sleeper",
    player: {
      name: player.name,
      nflTeam: player.club,
      platformId: player.face ?? player.id,
      playerKey: player.id,
      position: player.position as Position,
    },
    round,
    roundPick: ((no - 1) % board.teams) + 1,
  };
}

function Board(props: {
  readonly board: PastYearBoard;
  readonly taken: readonly Taken[];
}): JSX.Element {
  const { board, taken } = props;
  const picks = useMemo(() => taken.flatMap((t) => asPick(board, t) ?? []), [board, taken]);
  const teams = Array.from({ length: board.teams }, (_, i) => ({
    slot: i + 1,
    name: teamName(i + 1, board.seat),
  }));
  const next = taken.length + 1;
  const clock =
    next > board.teams * board.rounds
      ? null
      : { round: Math.ceil(next / board.teams), slot: seatAt(next, board.teams) };
  return (
    <section class="otpy-board">
      <h2>The board</h2>
      <DraftGrid
        teams={teams}
        rounds={board.rounds}
        slot={board.seat}
        clock={clock}
        auction={false}
        picks={picks}
      />
    </section>
  );
}
