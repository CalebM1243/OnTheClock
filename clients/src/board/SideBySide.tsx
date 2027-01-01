/** Every position at once on a wide screen (issue #2954): QB, RB, WR and TE side by side,
 * each in its own tiers, K and DEF together. Its script comes when it is first chosen. */
import type { JSX } from "preact";
import { written } from "./written";
import { useContext, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { CallMark } from "../calls/CallMark";
import { bareId } from "../core/player-id";
import { Tap } from "../player/Tap";
import { FOUR } from "../rankings/columns";
import { PlayerPic } from "../ui/PlayerPic";
import { StatusTag } from "../ui/StatusTag";
import { useAddedRows } from "../ui/added-rows";
import { DraftSpotContext } from "./DraftOrder";
import { boardFacts, noteFieldId, PriceTag } from "./facts";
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
      <style>{SIDE_CSS}</style>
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
        <CallMark player={player} />
        <TagChip note={note} always={false} />
        {kept && <span class="otb-badge otb-kept">Kept</span>}
        {!kept && auction !== null && !(auction.failed && auction.prices === null) && (
          <PriceTag auction={auction} player={player} />
        )}
        <span class="otb-side-value" data-second={auction === null ? undefined : "true"}>
          <span class="ot-sr">value </span>
          {written(player.value)}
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

/** Here and not with the Board's styles: it comes with the columns. */
const SIDE_CSS = `
/* Side by side (issue #2954): one short line a player, a column a position. */
.ots-frame:has(.otb-side) { max-width: 1480px; }
.otb-side { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--ot-space-3); align-items: start; margin-top: var(--ot-space-3); }
.otb-side-last { grid-column: 1 / -1; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-3); align-items: start; }
@media (min-width: 1300px) { .otb-side:has(> .otb-side-last) { grid-template-columns: repeat(4, minmax(0, 1fr)) minmax(0, 0.8fr); } .otb-side-last { grid-column: auto; grid-template-columns: minmax(0, 1fr); } }
.ots-frame .otb-side .otb-side-col { padding: 0 var(--ot-space-2) var(--ot-space-2); }
.otb-side-col h3 { position: sticky; top: var(--otb-bar-h, 56px); z-index: 1; margin: 0; padding: var(--ot-space-2) 0; background: var(--ot-surface); border-bottom: 1px solid var(--ot-line); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); }
.otb-side-count { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otb-side-col ol { list-style: none; margin: 0; padding: 0; }
.otb-side-tier { margin: var(--ot-space-2) 0 0; border-top: 2px solid var(--ot-line-strong); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 700; }
.otb-side-col li:first-child .otb-side-tier { border-top: 0; margin-top: var(--ot-space-1); }
.otb-side-row { position: relative; display: flex; align-items: center; gap: var(--ot-space-1); min-height: 32px; font-size: var(--ot-text-sm); }
.otb-side-row .op-pic { --d: 24px; }
.otb-side-rank { flex: none; min-width: 1.8em; text-align: right; color: var(--ot-muted); font-variant-numeric: tabular-nums; }
/* A club that doesn't fit beside the name wraps out of sight, whole. */
.otb-side-who { display: flex; flex: 1 1 0; flex-wrap: wrap; align-items: baseline; column-gap: var(--ot-space-1); min-width: 0; height: 1.5em; overflow: hidden; line-height: 1.5; white-space: nowrap; }
.otb-side-name { max-width: 100%; overflow: hidden; text-overflow: ellipsis; font-weight: 650; }
.otb-side-club { flex: none; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otb-side-row .otb-pricetag, .otb-side-value { flex: none; font-variant-numeric: tabular-nums; }
.otb-side-price { color: var(--ot-text-2); font-size: var(--ot-text-xs); }
.otb-side-value { font-weight: 700; }
.otb-side-row .otb-pricetag { gap: 0; }
.otb-side-row .otb-pricetag .otb-valnum { font-size: var(--ot-text-md); }
.otb-side-row .otb-pricetag small { font-size: var(--ot-text-xs); }
.otb-side-value[data-second] { font-weight: 400; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otb-side-row[data-kept] :is(.otb-side-name, .otb-side-value) { color: var(--ot-muted); }
.otb-side-row .otc-star { flex: none; width: 32px; min-width: 32px; min-height: 32px; height: 32px; padding: 0; border: 0; background: none; box-shadow: none; border-radius: var(--ot-radius-md); color: var(--ot-muted); position: relative; z-index: 1; }
.otb-side-row .otc-star[aria-pressed="true"] { color: var(--ot-accent-text); }
.otb-side-row .otc-star[data-failed="true"] { color: var(--ot-bad); }
.otb-side-row .otc-star:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otb-side-col .ot-btn { width: 100%; margin-top: var(--ot-space-2); }
@media (forced-colors: active) { .otb-side-row .otc-star[aria-pressed="true"] { color: Highlight; } }
`;
