/**
 * Two or three players of the Board side by side (issue #2065), in a sheet from the bottom of
 * a phone or a panel on a laptop. Everything shown is already in the Board's answer: nothing
 * is asked of the server. Loaded with `import()` when Compare is first pressed (views.tsx).
 */
import type { JSX } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";

import type { BoardOut, BoardPlayer } from "../core/api.gen";
import { bareId } from "../core/player-id";
import { shortName } from "../core/short-name";
import { browserTabHistory, type TabHistory } from "../league/tab-history";
import { TapName } from "../player/Tap";
import { Icon } from "../site/Icon";
import { showDialog, useOverPage, useSlide } from "../site/over-page";
import { SHEET_MOTION } from "../ui/leave";
import { PlayerPic } from "../ui/PlayerPic";
import { Star, TagsContext } from "../ui/tags";
import { besideHim, bestOf, compareWords } from "./compare-words";
import { DraftSpotContext } from "./DraftOrder";
import { changeText, positionRank, roundPick, TAG_LABEL, visible } from "./model";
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

/** The most names offered by one search. */
const OFFERED = 6;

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

function lines(chosen: readonly BoardPlayer[], about: LineAbout): Line[] {
  const points = chosen.map((p) => Math.round(p.points));
  const moved = chosen.map((p) => (changeText(p, about.board.adpDays) === "" ? 0 : p.adpChange));
  const tags = chosen.map((p) => about.notes.byId.get(p.playerId)?.tag);
  return [
    ...rankLines(chosen, about),
    { name: "Projected points", said: points.map(String), best: bestOf(points) },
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

/** The search over the Board's own list, for one of the places. */
function Search(props: {
  readonly players: readonly BoardPlayer[];
  readonly taken: ReadonlySet<string>;
  readonly label: string;
  readonly onPick: (playerId: string) => void;
  readonly onCancel: () => void;
}): JSX.Element {
  const [query, setQuery] = useState("");
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => field.current?.focus(), []);
  const found =
    query.trim() === ""
      ? []
      : visible(props.players, "all", query)
          .filter((p) => !props.taken.has(p.playerId))
          .slice(0, OFFERED);
  return (
    <div class="otb-cmp-search">
      <label for="otb-cmp-find">{props.label}</label>
      <div>
        <input
          ref={field}
          id="otb-cmp-find"
          type="search"
          autoComplete="off"
          spellcheck={false}
          maxLength={80}
          placeholder="A player or team"
          value={query}
          onInput={(event) => setQuery(event.currentTarget.value)}
        />
        <button type="button" class="ot-btn" onClick={props.onCancel}>
          Cancel
        </button>
      </div>
      <ul aria-label="Players found">
        {found.map((p) => (
          <li key={p.playerId}>
            <button type="button" onClick={() => props.onPick(p.playerId)}>
              <strong>{p.name}</strong> <span>{[p.position, p.team].join(" · ")}</span>
            </button>
          </li>
        ))}
      </ul>
      <p class="ot-sr" role="status">
        {query.trim() === "" ? "" : `${found.length} found`}
      </p>
    </div>
  );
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

/** Whether a tap landed beside the sheet: its own padding is the dialog too. */
function beside(box: HTMLElement | null, event: MouseEvent): boolean {
  if (box === null || event.target !== box) return false;
  const { top, bottom, left, right } = box.getBoundingClientRect();
  const { clientX: x, clientY: y } = event;
  return x < left || x > right || y < top || y > bottom;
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
    <div class="otb-cmp-body">
      {words.length > 0 && <p class="otb-cmp-words">{words.join(" ")}</p>}
      {searching !== null ? (
        <Search
          players={board.players}
          taken={new Set(chosen.map((p) => p.playerId))}
          label={
            searching < chosen.length ? `Instead of ${chosen[searching]?.name}` : "Add a player"
          }
          onPick={pick}
          onCancel={() => setSearching(null)}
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
    </div>
  );
}

export function CompareBoard(props: CompareBoardProps): JSX.Element {
  const own = useRef<TabHistory | undefined>(undefined);
  own.current ??= props.tabHistory ?? browserTabHistory(window);
  const { box, close } = useOverPage({
    tabHistory: own.current,
    from: props.from,
    onClose: props.onClose,
    show: showDialog,
  });
  const slide = useSlide(box, () => close());
  useEffect(() => {
    if (props.stale) close();
  }, [props.stale]);
  return (
    <dialog
      ref={box}
      class="otb-cmp"
      aria-labelledby="otb-cmp-title"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (beside(box.current, event)) close();
      }}
    >
      <style>{COMPARE_BOARD_CSS}</style>
      <div class="otb-cmp-head" {...slide}>
        <h2 id="otb-cmp-title">Compare players</h2>
        <button type="button" class="otb-cmp-close" aria-label="Close" onClick={() => close()}>
          <Icon name="x" />
        </button>
      </div>
      <Body place={props} />
    </dialog>
  );
}

const COMPARE_BOARD_CSS = `${SHEET_MOTION}
@media (max-width: 699px) { html:has(dialog.otb-cmp[open]) { overflow: hidden; } }
.otb-cmp { position: fixed; inset: auto 0 0; width: 100%; max-width: none; max-height: min(88vh, 88dvh); margin: 0; padding: 0; box-sizing: border-box; border: 0; overflow: auto; overscroll-behavior: contain; border-radius: var(--ot-radius-lg) var(--ot-radius-lg) 0 0; background: var(--ot-surface); color: var(--ot-text); font-family: var(--ot-font); font-size: var(--ot-text-base); line-height: 1.45; animation: ot-sheet-in var(--ot-slow) cubic-bezier(.2,.7,.2,1); }
@media (min-width: 700px) { .otb-cmp { inset: 0; width: 34rem; max-width: calc(100vw - 32px); height: fit-content; margin: auto; border-radius: var(--ot-radius-lg); } }
.otb-cmp::backdrop { background: rgb(0 0 0 / .55); animation: ot-in var(--ot-slow) ease-out; }
.otb-cmp[data-leaving] { animation: ot-sheet-out .15s ease-in forwards; }
.otb-cmp[data-leaving]::backdrop { animation: ot-out .15s ease-in forwards; }
.otb-cmp :is(h2, p) { margin: 0; }
.otb-cmp :is(button, input):focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otb-cmp-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-2); padding: var(--ot-space-3) var(--ot-space-3) 0 var(--ot-space-4); touch-action: none; }
.otb-cmp-head h2 { min-width: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); }
.otb-cmp-close { flex: none; display: grid; place-items: center; width: var(--ot-control); height: var(--ot-control); padding: 0; border: 0; border-radius: 50%; background: none; color: var(--ot-text); cursor: pointer; }
.otb-cmp-close svg { width: 22px; height: 22px; }
.otb-cmp-body { display: flex; flex-direction: column; gap: var(--ot-space-3); padding: var(--ot-space-3) var(--ot-space-4) max(var(--ot-space-5), env(safe-area-inset-bottom)); }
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
.otb-cmp-search { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otb-cmp-search > div { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.otb-cmp-search input { flex: 1 1 10em; min-width: 0; min-height: var(--ot-control); font-size: var(--ot-text-lg); }
.otb-cmp-search ul { list-style: none; margin: 0; padding: 0; }
.otb-cmp-search li button { width: 100%; min-height: var(--ot-control); padding: var(--ot-space-2) 0; border: 0; border-bottom: 1px solid var(--ot-line); background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.otb-cmp-search li span { color: var(--ot-muted); font-size: var(--ot-text-sm); }
`;
