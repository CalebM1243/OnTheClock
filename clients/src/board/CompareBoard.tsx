/**
 * Two or three players of the Board side by side (issue #2065), in a sheet from the bottom of
 * a phone or a panel on a laptop. Everything shown is already in the Board's answer: nothing
 * is asked of the server. Loaded with `import()` when Compare is first pressed (views.tsx).
 */
import type { JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { bothPoints } from "../calls/calls";
import { bareId } from "../core/player-id";
import { shortName } from "../core/short-name";
import type { TabHistory } from "../league/tab-history";
import { TapName } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import { Star, TagsContext } from "../ui/tags";
import { besideHim, bestOf, compareWords } from "./compare-words";
import { DraftSpotContext } from "./DraftOrder";
import { changeText, positionRank, roundPick, TAG_LABEL } from "./model";
import { PlayerSearch, Sheet } from "./Sheet";
import { AuctionContext, KeptContext, type Auction, type NoteActions } from "./views";

export interface CompareBoardProps {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  /** The player the comparison was opened for. */
  readonly playerId: string;
  /** The row's button, which gets the focus back. */
  readonly from: HTMLElement | null;
  readonly onClose: () => void;
  /** Another list has arrived: close. */
  readonly stale: boolean;
  readonly tabHistory?: TabHistory | undefined;
}

/** One row of numbers: what each says, and the number the better one is chosen by. */
interface Line {
  readonly name: string;
  readonly said: readonly string[];
  readonly best: number;
}

interface LineAbout {
  readonly board: BoardOut;
  readonly auction: Auction | null;
  readonly kept: (p: BoardPlayer) => boolean;
  readonly notes: NoteActions;
}

const DASH = "–";

/** What he goes for: the average pick, or in an auction the price and the most to bid. */
function costLines(chosen: readonly BoardPlayer[], about: LineAbout): Line[] {
  const { auction, board, kept } = about;
  const said = (p: BoardPlayer, text: string): string => (kept(p) ? "Kept" : text);
  if (auction === null) {
    const at = chosen.map((p) => (kept(p) || p.adp === null || p.adp < 1 ? null : p.adp));
    const texts = chosen.map((p, i) =>
      said(p, at[i] === null ? DASH : roundPick(p.adp as number, board.teams)),
    );
    return [{ name: "Average pick", said: texts, best: bestOf(at, true) }];
  }
  const prices = auction.prices;
  if (prices === null) return [];
  const of = (p: BoardPlayer) => prices.by.get(bareId(p.playerId));
  const price = chosen.map((p) => said(p, `$${of(p)?.price ?? 1}`));
  const most = chosen.map((p) => (kept(p) ? null : (of(p)?.bidUpTo ?? 1)));
  return [
    { name: "Likely price", said: price, best: -1 },
    {
      name: "Most to bid",
      said: chosen.map((p, i) => said(p, `$${most[i]}`)),
      best: bestOf(most),
    },
  ];
}

function rankLines(chosen: readonly BoardPlayer[], about: LineAbout): Line[] {
  const { players } = about.board;
  const oneSpot = new Set(chosen.map((p) => p.position)).size === 1;
  const ranks = chosen.map((p) => positionRank(p, players));
  const lines: Line[] = [
    {
      name: "Value rank",
      said: chosen.map((p, i) => `${p.position ?? "No. "}${ranks[i]}`),
      best: oneSpot ? bestOf(ranks, true) : -1,
    },
  ];
  if (!oneSpot) {
    const all = chosen.map((p) => p.valueRank);
    lines.push({ name: "Overall rank", said: all.map(String), best: bestOf(all, true) });
  }
  const tiers = chosen.map((p) => (p.positionTier > 0 ? p.positionTier : null));
  lines.push({
    name: "Tier",
    said: tiers.map((t) => (t === null ? "out" : String(t))),
    best: oneSpot ? bestOf(tiers, true) : -1,
  });
  return lines;
}

const pointsSaid = (p: BoardPlayer): string =>
  p.call === undefined ? p.points.toFixed(0) : bothPoints(p);

function lines(chosen: readonly BoardPlayer[], about: LineAbout): Line[] {
  const points = chosen.map((p) => Math.round(p.points));
  const moved = chosen.map((p) => (changeText(p, about.board.adpDays) === "" ? 0 : p.adpChange));
  const tags = chosen.map((p) => about.notes.byId.get(p.playerId)?.tag);
  return [
    ...rankLines(chosen, about),
    { name: "Projected points", said: chosen.map(pointsSaid), best: bestOf(points) },
    ...costLines(chosen, about),
    {
      name: "Average pick moved",
      said: chosen.map((p) => changeText(p, about.board.adpDays) || DASH),
      best: bestOf(moved),
    },
    { name: "Injury", said: chosen.map((p) => p.injury ?? DASH), best: -1 },
    { name: "Your tag", said: tags.map((t) => (t ? TAG_LABEL[t] : DASH)), best: -1 },
  ];
}

/** A player over his column: picture, name, his star and "Change". */
function Head(props: {
  readonly player: BoardPlayer;
  readonly short: boolean;
  readonly notes: NoteActions;
  readonly onChange: () => void;
}): JSX.Element {
  const { player } = props;
  return (
    <span role="columnheader">
      <PlayerPic player={player} source="sleeper" />
      <strong>
        <TapName player={player}>
          {props.short ? shortName(player.name, player.position) : player.name}
        </TapName>
      </strong>
      <small>{[player.position, player.team].filter(Boolean).join(" · ")}</small>
      <TagsContext.Provider value={props.notes.byId}>
        <Star playerId={player.playerId} name={player.name} />
      </TagsContext.Provider>
      <button
        type="button"
        class="otb-link"
        aria-label={`Change ${player.name}`}
        data-change={player.playerId}
        onClick={props.onChange}
      >
        Change
      </button>
    </span>
  );
}

function Table(props: {
  readonly chosen: readonly BoardPlayer[];
  readonly about: LineAbout;
  readonly onChange: (at: number) => void;
}): JSX.Element {
  const { chosen, about } = props;
  return (
    <div
      role="table"
      class="otb-cmp-table"
      aria-label={chosen.map((p) => p.name).join(" and ")}
      style={{ "--players": chosen.length }}
    >
      <div role="row" class="otb-cmp-heads">
        {chosen.map((p, at) => (
          <Head
            key={p.playerId}
            player={p}
            short={chosen.length > 2}
            notes={about.notes}
            onChange={() => props.onChange(at)}
          />
        ))}
      </div>
      {lines(chosen, about).map((line) => (
        <div role="row" key={line.name}>
          <span role="rowheader">{line.name}</span>
          {line.said.map((said, i) => (
            <span role="cell" key={chosen[i]?.playerId} data-best={line.best === i || undefined}>
              {said}
              {line.best === i && <span class="ot-sr">, better</span>}
            </span>
          ))}
        </div>
      ))}
    </div>
  );
}

/** Who is compared, and the one place a search is open for (`null`: none). */
function useChosen(props: CompareBoardProps) {
  const { players } = props.board;
  const [ids, setIds] = useState<readonly string[]>(() => {
    const first = players.find((p) => p.playerId === props.playerId);
    const second = first && besideHim(first, players);
    return [props.playerId, ...(second ? [second.playerId] : [])];
  });
  const [searching, setSearching] = useState<number | null>(null);
  const chosen = ids.flatMap((id) => players.find((p) => p.playerId === id) ?? []);
  const pick = (id: string): void => {
    const at = searching ?? ids.length;
    setIds(at < ids.length ? ids.map((old, i) => (i === at ? id : old)) : [...ids, id]);
    setSearching(null);
  };
  return { chosen, searching, setSearching, pick };
}

function Body(props: { readonly place: CompareBoardProps }): JSX.Element {
  const { board, notes } = props.place;
  const { chosen, searching, setSearching, pick } = useChosen(props.place);
  const auction = useContext(AuctionContext);
  const keeping = useContext(KeptContext);
  const picks = useContext(DraftSpotContext)?.picks ?? [];
  const kept = (p: BoardPlayer): boolean => keeping.has(bareId(p.playerId));
  const price =
    auction === null
      ? null
      : (p: BoardPlayer): number | null =>
          auction.prices === null ? null : (auction.prices.by.get(bareId(p.playerId))?.price ?? 1);
  const words = compareWords(chosen, { players: board.players, picks, price, kept });
  return (
    <>
      {words.length > 0 && <p class="otb-cmp-words">{words.join(" ")}</p>}
      {searching !== null ? (
        <PlayerSearch
          id="otb-cmp-find"
          players={board.players}
          taken={new Set(chosen.map((p) => p.playerId))}
          label={
            searching < chosen.length ? `Instead of ${chosen[searching]?.name}` : "Add a player"
          }
          onPick={pick}
          other="Cancel"
          onOther={() => setSearching(null)}
          focus
        />
      ) : (
        <>
          <Table chosen={chosen} about={{ board, auction, kept, notes }} onChange={setSearching} />
          {chosen.length < 3 && chosen.length < board.players.length && (
            <button type="button" class="ot-btn" onClick={() => setSearching(chosen.length)}>
              Add a third
            </button>
          )}
        </>
      )}
    </>
  );
}

export function CompareBoard(props: CompareBoardProps): JSX.Element {
  return (
    <Sheet
      title="Compare players"
      name="otb-cmp"
      css={COMPARE_BOARD_CSS}
      from={props.from}
      onClose={props.onClose}
      stale={props.stale}
      tabHistory={props.tabHistory}
    >
      <Body place={props} />
    </Sheet>
  );
}

const COMPARE_BOARD_CSS = `
.otb-cmp-words { font-weight: 600; }
.otb-cmp-table [role="row"] { display: grid; grid-template-columns: repeat(var(--players), minmax(0, 1fr)); gap: 2px var(--ot-space-2); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); text-align: center; overflow-wrap: anywhere; }
.otb-cmp-table .otb-cmp-heads { border-top: 0; align-items: start; }
.otb-cmp-heads > span { display: flex; flex-direction: column; align-items: center; gap: 2px; min-width: 0; max-width: 100%; }
.otb-cmp-heads :is(strong, .otb-link) { font-size: min(var(--ot-text-base), 5.6vw); }
.otb-cmp-heads strong { line-height: 1.2; max-width: 100%; }
.otb-cmp-heads .ot-tapname { display: inline-block; min-height: 24px; }
.otb-cmp-heads small, .otb-cmp-table [role="rowheader"] { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otb-cmp-table [role="rowheader"] { grid-column: 1 / -1; }
.otb-cmp-table [role="cell"] { font-variant-numeric: tabular-nums; }
.otb-cmp-table [data-best] { font-weight: 700; border-radius: var(--ot-radius-sm); background: var(--ot-raised); box-shadow: inset 0 -2px 0 var(--ot-accent-mark); }
@media (forced-colors: active) { .otb-cmp-table [data-best] { outline: 2px solid; outline-offset: -2px; } }
.otb-cmp .otc-star { width: var(--ot-control); height: var(--ot-control); border-radius: var(--ot-radius-md); color: var(--ot-muted); }
.otb-cmp .otc-star[aria-pressed="true"] { color: var(--ot-accent-text); } .otb-cmp .otc-star[data-failed="true"] { color: var(--ot-bad); }
.otb-cmp .otc-star:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
@media (forced-colors: active) { .otb-cmp .otc-star[aria-pressed="true"] { color: Highlight; } }
.otb-cmp-heads .otb-link { min-height: var(--ot-control); }
`;
