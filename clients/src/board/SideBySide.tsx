/** Every position at once on a wide screen (issue #2954): QB, RB, WR and TE side by side,
 * each in its own tiers, K and DEF together. Its script comes when it is first chosen. */
import type { JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { bareId } from "../core/player-id";
import { Tap } from "../player/Tap";
import { FOUR } from "../rankings/columns";
import { PlayerPic } from "../ui/PlayerPic";
import { StatusTag } from "../ui/StatusTag";
import { useAddedRows } from "../ui/added-rows";
import { DraftSpotContext } from "./DraftOrder";
import { boardFacts, noteFieldId, priceLine } from "./facts";
import { injuryText, listedOut, POSITIONS } from "./model";
import {
  AuctionContext,
  CompareContext,
  KeptContext,
  NoteEditor,
  RowStar,
  TagChip,
  type NoteActions,
} from "./views";

/** Rows a column shows before "Show all". */
export const FIRST = 30;

const NAMES: Readonly<Record<string, string>> = {
  ...Object.fromEntries(FOUR),
  K: "Kickers",
  DEF: "Defenses",
};

export interface SideBySideProps {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  /** Those the search and the filter leave. */
  readonly players: readonly BoardPlayer[];
}

export function SideBySide(props: SideBySideProps): JSX.Element {
  // A position nobody on the board plays has no column (a rookie draft).
  const there = POSITIONS.filter((p) => props.board.players.some((x) => x.position === p));
  const column = (position: string): JSX.Element => (
    <Column key={position} position={position} {...props} />
  );
  const last = there.filter((p) => p === "K" || p === "DEF");
  return (
    <div class="otb-side">
      {there.filter((p) => p !== "K" && p !== "DEF").map(column)}
      {last.length > 0 && <div class="otb-side-last">{last.map(column)}</div>}
    </div>
  );
}

/** A column's players in its own tiers, the hurt (no tier) after them. */
export function columnOrder(players: readonly BoardPlayer[]): BoardPlayer[] {
  return [
    ...players.filter((p) => p.positionTier > 0),
    ...players.filter((p) => p.positionTier <= 0),
  ];
}

const tierName = (tier: number): string => (tier > 0 ? `Tier ${tier}` : "Hurt");

function Column(props: SideBySideProps & { readonly position: string }): JSX.Element {
  const { position } = props;
  const players = columnOrder(props.players.filter((p) => p.position === position));
  const [all, setAll] = useState(false);
  const added = useAddedRows(all ? players.length : FIRST);
  const shown = all ? players : players.slice(0, FIRST);
  const id = `otb-side-${position}`;
  return (
    <section class="ots-card otb-side-col" aria-labelledby={id}>
      <h3 id={id} class="op-pos" data-pos={position}>
        {NAMES[position]} <span class="otb-side-count">{players.length}</span>
      </h3>
      {players.length === 0 && <p class="otb-empty">None match.</p>}
      <ol aria-labelledby={id}>
        {shown.map((player, at) => {
          const tier = player.positionTier;
          const starts = tier !== shown[at - 1]?.positionTier;
          return (
            <li key={player.playerId}>
              {starts && <p class="otb-side-tier">{tierName(tier)}</p>}
              <SideRow player={player} board={props.board} notes={props.notes} />
            </li>
          );
        })}
      </ol>
      {players.length > shown.length && (
        <button
          type="button"
          class="ot-btn"
          onClick={(e) => {
            added(e.currentTarget, FIRST);
            setAll(true);
          }}
        >
          Show all {players.length}
        </button>
      )}
    </section>
  );
}

/** One line: his place overall, picture, name, club and bye, value and the star. */
function SideRow(props: {
  readonly player: BoardPlayer;
  readonly board: BoardOut;
  readonly notes: NoteActions;
}): JSX.Element {
  const { player, board, notes } = props;
  const [editing, setEditing] = useState(false);
  const kept = useContext(KeptContext).has(bareId(player.playerId));
  const auction = useContext(AuctionContext);
  const picks = useContext(DraftSpotContext)?.picks;
  const compare = useContext(CompareContext);
  const note = notes.byId.get(player.playerId);
  const write = (): void => {
    setEditing(true);
    // After the view has closed and handed focus back.
    setTimeout(() => document.getElementById(noteFieldId(player.playerId))?.focus(), 0);
  };
  return (
    <>
      <div class="otb-side-row ot-taps" data-kept={kept ? "true" : undefined}>
        <span class="otb-side-rank" title="Rank by our value">
          {player.valueRank}
        </span>
        <Tap
          player={{ ...player, facts: boardFacts(player, board, write, auction, picks, compare) }}
          alone={editing}
          pic={<PlayerPic player={player} source="sleeper" size="s" />}
        />
        <span class="otb-side-who">
          <span class="otb-side-name" title={player.name}>
            {player.name}
          </span>
          <span class="otb-side-club">
            {player.team}
            {player.bye !== null && (
              <>
                {" "}
                <span aria-hidden="true">{player.bye}</span>
                <span class="ot-sr">bye week {player.bye}</span>
              </>
            )}
          </span>
        </span>
        {player.injury !== null && (
          <StatusTag
            short
            status={player.injury}
            about={listedOut(player) ? injuryText(player) : undefined}
            season={board.standsInFor === null ? null : board.season}
          />
        )}
        <TagChip note={note} always={false} />
        {kept ? (
          <span class="otb-badge otb-kept">Kept</span>
        ) : (
          auction !== null && <span class="otb-side-price">{priceLine(auction, player)}</span>
        )}
        <span class="otb-side-value">
          <span class="ot-sr">value </span>
          {player.value.toFixed(0)}
        </span>
        <RowStar player={player} note={note} />
      </div>
      {editing && (
        <NoteEditor
          player={player}
          note={note}
          onSave={notes.save}
          onDone={() => setEditing(false)}
        />
      )}
    </>
  );
}
