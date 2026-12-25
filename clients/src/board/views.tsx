/** The board's lists: tiers, sleepers and reaches, ADP movers, and one player's row. */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer, NoteOut } from "../core/api.gen";
import { EmptyState } from "../site/PageTitle";
import { PlayerPic } from "../ui/PlayerPic";
import { Tap, type Facts } from "../player/Tap";
import { teamWash } from "../ui/team-colors";
import { MAX_NOTE } from "./load";
import { TierStrip, tierHeadId } from "./TierStrip";
import {
  changeText,
  gaps,
  gapText,
  hurtTargets,
  hurtTargetsText,
  injuryText,
  listedOut,
  movers,
  POSITIONS,
  roundPick,
  TAG_LABEL,
  TAGS,
  tiersOf,
  visible,
  type PositionFilter,
  type Tag,
  type Tier,
} from "./model";

export interface NoteActions {
  readonly byId: ReadonlyMap<string, NoteOut>;
  /** Save (both empty: remove); whether it worked. */
  readonly save: (playerId: string, tag: Tag | null, note: string) => Promise<boolean>;
  /** The first read of the notes failed, and none has worked since. */
  readonly readFailed: boolean;
  /** Read the notes from the server again (and keep them); `null` when that failed. */
  readonly readAll: () => Promise<ReadonlyMap<string, NoteOut> | null>;
  /** Save these notes one after the other; stops at the first that fails, with why. */
  readonly restore: (
    notes: readonly { playerId: string; tag: Tag | null; note: string }[],
    onWait?: () => void,
  ) => Promise<{ readonly done: number; readonly failed: string | null }>;
}

interface ListProps {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  /** Opens My notes; the tiers' notice offers it. */
  readonly onSeeNotes?: (() => void) | undefined;
}

/** One line when a player you want is hurt; nothing otherwise. Never reorders anything. */
export function HurtTargetsNotice(props: {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly onSeeNotes?: (() => void) | undefined;
}): JSX.Element | null {
  const text = hurtTargetsText(hurtTargets(props.board.players, props.notes.byId));
  if (text === "") return null;
  return (
    <p class="otb-hurt-notice" role="status">
      {text}
      {props.onSeeNotes !== undefined && (
        <>
          {" "}
          <button type="button" class="otb-link" onClick={props.onSeeNotes}>
            See my notes
          </button>
        </>
      )}
    </p>
  );
}

export function TiersView(props: ListProps): JSX.Element {
  const { board, notes, onSeeNotes } = props;
  const [position, setPosition] = useState<PositionFilter>("all");
  const [query, setQuery] = useState("");
  const shown = visible(board.players, position, query);
  const tiers = tiersOf(shown, position);
  const searching = query.trim() !== "";
  const section = useRef<HTMLElement>(null);
  const choose = (next: PositionFilter): void => {
    setPosition(next);
    toTop(section.current);
  };
  return (
    <section
      ref={section}
      class="ots-card otb-section"
      data-plain="true"
      aria-labelledby="otb-tiers-title"
    >
      <div class="otb-head">
        <h2 id="otb-tiers-title">{position === "all" ? "Overall tiers" : `${position} tiers`}</h2>
        <p class="otb-count" role="status">
          {shown.length} players in {tiers.filter((t) => t.number > 0).length} tiers
        </p>
      </div>
      <Filters position={position} onPosition={choose} query={query} onQuery={setQuery} />
      {!searching && <TierStrip tiers={tiers} />}
      <HurtTargetsNotice board={board} notes={notes} onSeeNotes={onSeeNotes} />
      {tiers.some((t) => t.number === 0) && <InjuredNote />}
      {shown.length === 0 && <NoPlayers query={query.trim()} position={position} />}
      {tiers.map((tier, at) => (
        <div
          key={tier.number}
          class={`otb-tier ${tier.number === 0 ? "otb-tier-out" : `otb-tier-${Math.min(tier.number, 8)}`}${isTop(tier) ? " otb-tier-top" : ""}`}
        >
          <TierHead
            tier={tier}
            next={tiers[at + 1]?.number === 0 ? undefined : tiers[at + 1]?.players}
            searching={searching}
          />
          <ol class="otb-rows">
            {tier.players.map((p) => (
              <PlayerRow
                key={p.playerId}
                player={p}
                board={board}
                notes={notes}
                large={isTop(tier)}
              />
            ))}
          </ol>
        </div>
      ))}
    </section>
  );
}

/** The position chips and the search box, over every list of tiers. */
function Filters(props: {
  readonly position: PositionFilter;
  readonly onPosition: (position: PositionFilter) => void;
  readonly query: string;
  readonly onQuery: (query: string) => void;
}): JSX.Element {
  return (
    <div class="otb-filters">
      <div class="ot-chips otb-chips" role="group" aria-label="Position">
        {(["all", ...POSITIONS] as const).map((p) => (
          <button
            key={p}
            type="button"
            class="otb-chip"
            data-pos={p}
            aria-pressed={props.position === p}
            onClick={() => props.onPosition(p)}
          >
            {p === "all" ? "All" : p}
          </button>
        ))}
      </div>
      <label class="otb-search">
        <span class="otb-search-label">Find a player or team</span>
        <input
          type="search"
          placeholder="Find a player or team"
          maxLength={40}
          value={props.query}
          onInput={(e) => props.onQuery((e.target as HTMLInputElement).value)}
        />
      </label>
    </div>
  );
}

/** A tier's name and size, and how far value falls to the next one. A search leaves players out,
 * so its tiers are not compared. */
function TierHead(props: {
  readonly tier: Tier;
  readonly next: readonly BoardPlayer[] | undefined;
  readonly searching: boolean;
}): JSX.Element {
  const { number, players } = props.tier;
  return (
    <h3 id={tierHeadId(number)} tabIndex={-1}>
      <span class="otb-tier-badge">{number === 0 ? "Injured, not tiered" : `Tier ${number}`}</span>
      <span class="otb-tier-size">
        {players.length} player{players.length === 1 ? "" : "s"}
      </span>
      <span class="otb-tier-drop">{!props.searching && dropText(players, props.next)}</span>
    </h3>
  );
}

/** Back to the list's title, when it has been scrolled past: a new list starts at its top. */
function toTop(section: HTMLElement | null): void {
  if (section !== null && section.getBoundingClientRect().top < 0) section.scrollIntoView?.();
}

function NoPlayers(props: {
  readonly query: string;
  readonly position: PositionFilter;
}): JSX.Element {
  const kind = props.position === "all" ? "player or team" : props.position;
  return (
    <EmptyState>
      <p>
        {props.query === ""
          ? "There are no players here yet."
          : `No ${kind} matches “${props.query}”. Check the spelling, or clear the search.`}
      </p>
    </EmptyState>
  );
}

/** The first tier gets large cards when it is as short as a first tier should be. */
const isTop = (tier: Tier): boolean => tier.number === 1 && tier.players.length <= 3;

function InjuredNote(): JSX.Element {
  return (
    <p class="otb-count">
      Players listed out, on injured reserve or PUP are kept out of the tiers. They go back in the
      tiers when their status clears.
    </p>
  );
}

/** A value bar's width in percent of the top player's: never under 2 (so it shows) or over 100. */
export function barPercent(value: number, top: number): number {
  return Math.max(2, Math.min(100, (value / top) * 100));
}

/** How far value falls from this tier's last player to the next tier's first: the
 * cost of waiting a tier. Empty for the last tier. */
export function dropText(
  tier: readonly BoardPlayer[],
  next: readonly BoardPlayer[] | undefined,
): string {
  const last = tier[tier.length - 1];
  const first = next?.[0];
  if (last === undefined || first === undefined) return "";
  const drop = last.value - first.value;
  return drop >= 1 ? `next tier is ${drop.toFixed(0)} lower` : "";
}

export function GapsView(props: ListProps): JSX.Element {
  const { board, notes } = props;
  const { sleepers, overvalued } = gaps(board.players);
  return (
    <div class="ots-two">
      <section
        class="ots-card otb-section otb-up"
        data-plain="true"
        aria-labelledby="otb-sleepers-title"
      >
        <h2 id="otb-sleepers-title">
          <span aria-hidden="true">▲ </span>Sleepers
        </h2>
        <p class="ots-meaning">
          The room drafts these players well after our value says they are worth: you can likely
          wait on them, or take them a bit early and still win the pick.
        </p>
        <Rows
          players={sleepers}
          board={board}
          notes={notes}
          empty="No big sleepers in this format."
        />
      </section>
      <section
        class="ots-card otb-section otb-down"
        data-plain="true"
        aria-labelledby="otb-reaches-title"
      >
        <h2 id="otb-reaches-title">
          <span aria-hidden="true">▼ </span>Overvalued
        </h2>
        <p class="ots-meaning">
          The room takes these players well before our value: someone else will likely pay the
          price, so plan around them.
        </p>
        <Rows
          players={overvalued}
          board={board}
          notes={notes}
          empty="Nobody is badly overvalued."
        />
      </section>
    </div>
  );
}

export function MoversView(props: ListProps): JSX.Element {
  const { board, notes } = props;
  if (board.adpDays === null)
    return (
      <section class="ots-card otb-section" data-plain="true" aria-labelledby="otb-movers-title">
        <h2 id="otb-movers-title">ADP movers</h2>
        <p>
          Handcuff keeps one copy of Sleeper's ADP a day and has {board.historyDays} so far. Movers
          show once there are two days to compare; a week gives the clearest picture.
        </p>
      </section>
    );
  const { rising, falling } = movers(board.players);
  const days = `over the last ${board.adpDays} day${board.adpDays === 1 ? "" : "s"}`;
  return (
    <div class="ots-two">
      <section
        class="ots-card otb-section otb-up"
        data-plain="true"
        aria-labelledby="otb-rising-title"
      >
        <h2 id="otb-rising-title">
          <span aria-hidden="true">▲ </span>Rising
        </h2>
        <p class="ots-meaning">
          Drafted earlier {days}: news, a role, hype. Act before the room does.
        </p>
        <Rows players={rising} board={board} notes={notes} empty="Nobody moved up much." />
      </section>
      <section
        class="ots-card otb-section otb-down"
        data-plain="true"
        aria-labelledby="otb-falling-title"
      >
        <h2 id="otb-falling-title">
          <span aria-hidden="true">▼ </span>Falling
        </h2>
        <p class="ots-meaning">Drafted later {days}. Check why before you pass or pounce.</p>
        <Rows players={falling} board={board} notes={notes} empty="Nobody moved down much." />
      </section>
    </div>
  );
}

export function Rows(
  props: ListProps & {
    readonly players: readonly BoardPlayer[];
    readonly empty: string;
  },
): JSX.Element {
  if (props.players.length === 0) return <p class="otb-empty">{props.empty}</p>;
  return (
    <ol class="otb-rows">
      {props.players.map((p) => (
        <PlayerRow key={p.playerId} player={p} board={props.board} notes={props.notes} />
      ))}
    </ol>
  );
}

function noteFieldId(playerId: string): string {
  return `otb-note-${playerId.replace(/[^A-Za-z0-9_-]/g, "")}`;
}

/** What the board already knows of him, for the player view. */
export function boardFacts(player: BoardPlayer, board: BoardOut, write: () => void): Facts {
  const ahead = board.players.filter(
    (p) => p.position === player.position && p.valueRank < player.valueRank,
  ).length;
  const move = changeText(player, board.adpDays);
  return {
    tiles: [
      {
        name: "Value rank",
        value: `${player.position ?? "No. "}${ahead + 1}`,
        under: player.positionTier > 0 ? `tier ${player.positionTier}` : "out",
      },
      { name: "Projected", value: player.points.toFixed(0), under: "points" },
      ...(player.adp === null || player.adp < 1
        ? []
        : [
            {
              name: "Avg pick",
              value: roundPick(player.adp, board.teams),
              under: move === "" ? undefined : move,
            },
          ]),
    ],
    ways: [{ label: "Write a note", run: write }],
  };
}

function NoteButton(props: {
  readonly player: BoardPlayer;
  readonly noted: boolean;
  readonly editing: boolean;
  readonly onClick: () => void;
}): JSX.Element {
  const { player, noted, editing } = props;
  return (
    <button
      type="button"
      class="otb-edit"
      data-noted={noted ? "true" : undefined}
      aria-expanded={editing}
      aria-label={`${noted ? "Edit" : "Add"} note on ${player.name}`}
      title={noted ? "Edit note" : "Add a note"}
      onClick={props.onClick}
    >
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
        <path
          d="M2.5 13.5l.7-3L10.8 2.9a1.3 1.3 0 0 1 1.8 0l.5.5a1.3 1.3 0 0 1 0 1.8L5.5 12.8z"
          fill={noted ? "currentColor" : "none"}
          stroke="currentColor"
          stroke-width="1.4"
          stroke-linejoin="round"
        />
      </svg>
    </button>
  );
}

export function PlayerRow(props: {
  readonly player: BoardPlayer;
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly large?: boolean;
}): JSX.Element {
  const { player, board, notes } = props;
  const [editing, setEditing] = useState(false);
  const note = notes.byId.get(player.playerId);
  const top = Math.max(1, ...board.players.map((p) => p.value));
  const write = (): void => {
    setEditing(true);
    // After the view has closed and handed focus back.
    setTimeout(() => document.getElementById(noteFieldId(player.playerId))?.focus(), 0);
  };
  return (
    <li class="otb-row ot-taps" style={{ "--team": teamWash(player.team) }}>
      <span class="otb-rank" title="Rank by our value">
        {player.valueRank}
      </span>
      <Tap
        player={{ ...player, facts: boardFacts(player, board, write) }}
        alone={editing}
        pic={<PlayerPic player={player} source="sleeper" size={props.large === true ? "l" : "m"} />}
      />
      <span class="otb-main">
        <span class="otb-name">{player.name}</span>
        <span class="otb-meta">
          <span class="ot-pos" data-pos={player.position ?? ""}>
            {player.position ?? "?"}
          </span>
          {player.team !== null && <span class="otb-team">{player.team}</span>}
          <span class="otb-num" title="Projected points">
            {player.points.toFixed(0)} pts
          </span>
          <span class="otb-num" title="Average draft position">
            ADP {roundPick(player.adp, board.teams)}
          </span>
        </span>
        <Badges
          player={player}
          days={board.adpDays}
          asOf={board.standsInFor === null ? null : board.season}
          note={note}
        />
        {note !== undefined && note.note !== "" && <span class="otb-note">“{note.note}”</span>}
      </span>
      <span
        class="otb-val"
        title={`Value ${player.value.toFixed(1)} (the top player is ${top.toFixed(0)})`}
      >
        <span class="otb-valnum">
          <small>value </small>
          {player.value.toFixed(0)}
        </span>
        <span class="otb-bar" aria-hidden="true">
          <i style={{ width: `${barPercent(player.value, top)}%` }} />
        </span>
      </span>
      <NoteButton
        player={player}
        noted={note !== undefined}
        editing={editing}
        onClick={() => setEditing(!editing)}
      />
      {editing && (
        <NoteEditor
          player={player}
          note={note}
          onSave={notes.save}
          onDone={() => setEditing(false)}
        />
      )}
    </li>
  );
}

function Badges(props: {
  readonly player: BoardPlayer;
  readonly days: number | null;
  /** The season the injury statuses are from, when it is not the one being drafted. */
  readonly asOf: string | null;
  readonly note: NoteOut | undefined;
}): JSX.Element {
  const { player, note } = props;
  const gap = gapText(player);
  const move = changeText(player, props.days);
  const rising = (player.adpChange ?? 0) > 0;
  return (
    <span class="otb-badges">
      {player.label !== null && (
        <span class={`otb-badge otb-${player.label}`} title={gap}>
          {player.label === "sleeper" ? "▲ Sleeper" : "▼ Overvalued"}
          <span class="otb-sr">: {gap}</span>
        </span>
      )}
      {move !== "" && (
        <span class={`otb-badge ${rising ? "otb-rise" : "otb-fall"}`}>
          {rising ? "↑" : "↓"} {move}
        </span>
      )}
      {listedOut(player) && (
        <span class="otb-badge otb-injured" title={injuryText(player)}>
          ✚ {player.injury}
          {props.asOf !== null && ` (as of ${props.asOf})`}
          <span class="otb-sr">: {injuryText(player)}</span>
        </span>
      )}
      {player.injury !== null && !listedOut(player) && (
        <span class="otb-badge otb-hurt">✚ {player.injury}</span>
      )}
      {note?.tag && <span class={`otb-badge otb-tag-${note.tag}`}>{TAG_LABEL[note.tag]}</span>}
    </span>
  );
}

export function NoteEditor(props: {
  readonly player: BoardPlayer;
  readonly note: NoteOut | undefined;
  readonly onSave: NoteActions["save"];
  readonly onDone: () => void;
}): JSX.Element {
  const { player, note } = props;
  const [tag, setTag] = useState<Tag | null>(note?.tag ?? null);
  const [text, setText] = useState(note?.note ?? "");
  const [busy, setBusy] = useState(false);
  const submit = async (nextTag: Tag | null, nextText: string): Promise<void> => {
    setBusy(true);
    const ok = await props.onSave(player.playerId, nextTag, nextText);
    setBusy(false);
    if (ok) props.onDone();
  };
  const id = noteFieldId(player.playerId);
  return (
    <form
      class="otb-editor"
      onSubmit={(e) => {
        e.preventDefault();
        void submit(tag, text);
      }}
    >
      <fieldset>
        <legend>Tag {player.name}</legend>
        {[null, ...TAGS].map((t) => (
          <label key={t ?? "none"} class={`otb-tagpick otb-tag-${t ?? "none"}`}>
            <input type="radio" name={`${id}-tag`} checked={tag === t} onChange={() => setTag(t)} />
            {t === null ? "No tag" : TAG_LABEL[t]}
          </label>
        ))}
      </fieldset>
      <label for={id}>Note (only you see it)</label>
      <textarea
        id={id}
        rows={2}
        maxLength={MAX_NOTE}
        value={text}
        onInput={(e) => setText((e.target as HTMLTextAreaElement).value)}
      />
      <div class="otb-editor-buttons">
        <button type="submit" disabled={busy}>
          Save
        </button>
        {note !== undefined && (
          <button
            type="button"
            class="otb-quiet"
            disabled={busy}
            onClick={() => void submit(null, "")}
          >
            Remove
          </button>
        )}
        <button type="button" class="otb-quiet" onClick={props.onDone}>
          Cancel
        </button>
      </div>
    </form>
  );
}
