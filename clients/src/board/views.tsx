/** The board's lists: tiers, bargains and overpriced, who is moving, and one player's row. */
import { ordinal } from "../core/ordinal";
import { written } from "./written";
import { useWide } from "../rankings/columns";
import {
  createContext,
  Fragment,
  type ComponentChildren,
  type FunctionComponent,
  type JSX,
} from "preact";
import { useCallback, useContext, useMemo, useRef, useState } from "preact/hooks";

import { oneOf, useKept } from "../site/keep-choice";

import type { BoardOut, BoardPlayer, NoteOut } from "../core/api.gen";
import { EmptyState } from "../site/PageTitle";
import { PlayerPic } from "../ui/PlayerPic";
import { Tap } from "../player/Tap";
import { useGrowing } from "../ui/growing";
import { StatusTag } from "../ui/StatusTag";
import { teamWash } from "../ui/team-colors";
import { MAX_NOTE } from "./load";
import type { CompareBoardProps } from "./CompareBoard";
import type { Prices } from "./prices";
import { bareId } from "../core/player-id";
import { NO_ROOKIES } from "../core/no-rookies";
import { CallBadge } from "../calls/CallMark";
import { STAR_TAG } from "../core/my-list";
import { Star, TagsContext } from "../ui/tags";
import { TierStrip, tierHeadId } from "./TierStrip";
import { Toolbar } from "./Toolbar";
import {
  KindChoice,
  LazySideBySide,
  LazyTierChart,
  SideChoice,
  useKind,
  useSide,
  type Kind,
} from "./ChartChoice";
import { useFilter, type Filtering } from "./use-filter";
import type { Pick } from "../core/pick-order";
import { orderBlocks } from "./draft-order";
import type { ListOrder } from "./use-list-order";
import { boardFacts, noteFieldId, PriceTag } from "./facts";
import {
  DraftLengthContext,
  DraftSpotContext,
  OrderChoice,
  OrderWords,
  PickLine,
  useOrder,
  type Order,
} from "./DraftOrder";
import {
  changeText,
  gaps,
  isBargain,
  isOverpriced,
  gapText,
  priceGaps,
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
  listIsNewer,
} from "./model";

export interface NoteActions {
  readonly byId: ReadonlyMap<string, NoteOut>;
  /** What the server has, where it differs from what is shown (use-notes.ts). */
  readonly saved?: ReadonlyMap<string, NoteOut>;
  /** The order of "My list". */
  readonly listOrder?: ListOrder;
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
  /** The last paste of the person's own rankings, so it can be undone while the page is open. */
  readonly pasted?: Pasted | null;
  readonly setPasted?: (pasted: Pasted | null) => void;
}

export interface Pasted {
  /** How many players it saved. */
  readonly count: number;
  /** Takes it back; what to say. */
  readonly undo: () => Promise<string>;
}

interface ListProps {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  /** Opens My list; the tiers' notice offers it. */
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
            See My list
          </button>
        </>
      )}
    </p>
  );
}

/** Which numbers the list is made of, after its count: "2026 projections", and why when they
 * stand in for another season's. */
export function numbersFrom(board: BoardOut, twoQb: boolean): string {
  const season = `${board.season ?? "last season's"} projections`;
  const why = !board.standsInFor
    ? ""
    : board.unread
      ? ` (${board.standsInFor}'s couldn't be read)`
      : `, until ${board.standsInFor}'s are out`;
  return `${season}${why}${twoQb ? " · superflex list" : ""}`;
}

const AT_POSITION = oneOf<PositionFilter>("all", ...POSITIONS);

export function TiersView(
  props: ListProps & {
    readonly twoQb?: boolean;
    readonly dynasty?: boolean;
  },
): JSX.Element {
  const { board, notes, onSeeNotes } = props;
  const rookies = useContext(RookiesContext);
  const [position, setPosition] = useKept<PositionFilter>("board.position", AT_POSITION, "all");
  const [query, setQuery] = useState("");
  const searching = query.trim() !== "";
  const spot = useContext(DraftSpotContext);
  const { offered, order, choose: chooseOrder } = useOrder(spot, board.players);
  const [kind, setKind] = useKind();
  // One position can be drawn; every position at once can't (issue #2115).
  const charted = position !== "all" && kind === "chart";
  const inOrder = !charted && order === "draft";
  const side = useSide(board, position === "all" && !inOrder);
  const filter = useFilter({
    board,
    notes: notes.byId,
    position,
    query: query.trim(),
    rookieList: rookies,
  });
  const shown = filter.players;
  const tiers = useMemo(() => tiersOf(shown, position), [shown, position]);
  // Its bar for every player is not drawn again for a note.
  const strip = useMemo(() => <TierStrip tiers={tiers} />, [tiers]);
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
      <h2 id="otb-tiers-title" class="otb-sr">
        {side.on ? "Tiers by position" : tiersTitle(position, rookies, inOrder)}
      </h2>
      <Toolbar
        positions={rookies ? rookiePositions(board, position) : POSITIONS}
        position={position}
        onPosition={choose}
        query={query}
        onQuery={setQuery}
        after={filter.chip}
      />
      {props.dynasty === true && <OneSeason />}
      {inOrder && spot !== null && <OrderWords spot={spot} />}
      <Listed
        charted={charted}
        side={side.on}
        kind={<HowShown position={position} kind={kind} onKind={setKind} side={side} />}
        order={offered ? order : null}
        onOrder={chooseOrder}
        strip={searching || filter.on || inOrder || side.on ? null : strip}
        inOrder={inOrder}
        tiers={tiers}
        players={shown}
        position={position}
        query={query.trim()}
        filter={filter}
        board={board}
        notes={notes}
        onSeeNotes={onSeeNotes}
      />
      <Count
        players={shown.length}
        tiers={inOrder ? null : tiers}
        board={board}
        twoQb={props.twoQb === true}
      />
    </section>
  );
}

const NO_PICKS: readonly Pick[] = [];

/** From here the tier chart fits beside both choices of one position. */
const ROW_WIDE = "(min-width: 701px)";

/** The other way to draw this list, where there is one. */
function HowShown(props: {
  readonly position: PositionFilter;
  readonly kind: Kind;
  readonly onKind: (kind: Kind) => void;
  readonly side: ReturnType<typeof useSide>;
}): JSX.Element | null {
  const { position, side } = props;
  if (position !== "all") return <KindChoice kind={props.kind} onKind={props.onKind} />;
  return side.offered ? <SideChoice on={side.on} onSide={side.choose} /> : null;
}

/** On a phone the tier chart stands beside the one choice of order. Without that choice, or
 * with two, it would take a line of its own over the players: it follows the second tier. */
function useStripBelow(position: PositionFilter, order: Order | null): boolean {
  const wide = useWide(ROW_WIDE);
  return !wide && (position !== "all" || order === null);
}

/** Everything between the toolbar and the count: the players as a list or, for one position,
 * as a chart, with what stands over either. */
function Listed(props: {
  readonly charted: boolean;
  /** The four positions side by side, in place of the list. */
  readonly side: boolean;
  /** "List" or "Chart" for one position; "List" or "Side by side" for all of them. */
  readonly kind: JSX.Element;
  readonly order: Order | null;
  readonly onOrder: (order: Order) => void;
  readonly strip: JSX.Element | null;
  readonly inOrder: boolean;
  readonly tiers: readonly Tier[];
  readonly players: readonly BoardPlayer[];
  readonly position: PositionFilter;
  readonly query: string;
  readonly filter: Filtering;
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly onSeeNotes?: (() => void) | undefined;
}): JSX.Element {
  const { board, notes, position, query, filter, charted, inOrder } = props;
  const spot = useContext(DraftSpotContext);
  // Some players are left out, so tiers next to each other aren't compared.
  const partial = query !== "" || filter.on;
  const below = useStripBelow(position, props.order);
  return (
    <>
      <ChartRow
        kind={props.kind}
        order={charted ? null : props.order}
        onOrder={props.onOrder}
        strip={charted || below ? null : props.strip}
      />
      <HurtTargetsNotice board={board} notes={notes} onSeeNotes={props.onSeeNotes} />
      {!charted && !inOrder && props.tiers.some((t) => t.number === 0) && <InjuredNote />}
      {filter.line}
      {props.players.length === 0 &&
        (filter.nothing ?? <NothingListed board={board} query={query} position={position} />)}
      {props.side ? (
        <LazySideBySide board={board} notes={notes} players={props.players} />
      ) : charted ? (
        <LazyTierChart
          board={board}
          notes={notes}
          position={position}
          players={props.players}
          searching={partial}
        />
      ) : (
        <List
          inOrder={inOrder}
          tiers={props.tiers}
          players={props.players}
          picks={spot?.picks ?? NO_PICKS}
          list={`${position} ${query}${filter.key}`}
          board={board}
          notes={notes}
          searching={partial}
          between={below ? props.strip : null}
        />
      )}
    </>
  );
}

function NothingListed(props: {
  readonly board: BoardOut;
  readonly query: string;
  readonly position: PositionFilter;
}): JSX.Element {
  const rookies = useContext(RookiesContext);
  if (rookies && props.board.players.length === 0) return <NoRookies />;
  return <NoPlayers query={props.query} position={props.position} />;
}

/** Before a rookie draft: the positions that have a rookie, and the one that is chosen. */
function rookiePositions(board: BoardOut, chosen: PositionFilter): (typeof POSITIONS)[number][] {
  return POSITIONS.filter((p) => p === chosen || visible(board.players, p, "").length > 0);
}

/** One row: how the list is drawn, its order where that is offered, and the tier chart. */
function ChartRow(props: {
  readonly kind: JSX.Element;
  readonly order: Order | null;
  readonly onOrder: (order: Order) => void;
  readonly strip: JSX.Element | null;
}): JSX.Element {
  return (
    <div class="otb-chartrow">
      {props.kind}
      {props.order !== null && <OrderChoice order={props.order} onOrder={props.onOrder} />}
      {props.strip}
    </div>
  );
}

/** How many players and what numbers, after the list; a search's answer is read out. */
function Count(props: {
  readonly players: number;
  /** Null in draft order, which has none. */
  readonly tiers: readonly Tier[] | null;
  readonly board: BoardOut;
  readonly twoQb: boolean;
}): JSX.Element {
  const tiers = props.tiers?.filter((t) => t.number > 0).length;
  return (
    <p class="otb-count" role="status">
      <span>{`${props.players} players${tiers === undefined ? "" : ` in ${tiers} tiers`}`}</span>{" "}
      <span>· {numbersFrom(props.board, props.twoQb)}</span>
    </p>
  );
}

/** The players, in their tiers or in the order they usually go. */
function List(props: {
  readonly inOrder: boolean;
  readonly tiers: readonly Tier[];
  readonly players: readonly BoardPlayer[];
  readonly picks: readonly Pick[];
  readonly list: string;
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly searching: boolean;
  /** Stands after the second tier: the first two are what the page opens on. */
  readonly between: JSX.Element | null;
}): JSX.Element {
  const { board, notes, list } = props;
  if (props.inOrder) {
    return (
      <OrderCards
        players={props.players}
        picks={props.picks}
        list={`draft ${list}`}
        board={board}
        notes={notes}
      />
    );
  }
  return (
    <TierCards
      tiers={props.tiers}
      list={list}
      board={board}
      notes={notes}
      searching={props.searching}
      between={props.between}
    />
  );
}

function tiersTitle(position: PositionFilter, rookies: boolean, inOrder: boolean): string {
  if (inOrder) return position === "all" ? "Draft order" : `${position} draft order`;
  if (position === "all") return rookies ? "Rookies for your draft" : "Overall tiers";
  return `${position} ${rookies ? "rookies" : "tiers"}`;
}

function NoRookies(): JSX.Element {
  return (
    <EmptyState>
      <p>{NO_ROOKIES}</p>
    </EmptyState>
  );
}

/** A dynasty league's line (issue #1567): the list rates one season, and the way to the
 * values that look further ahead. */
function OneSeason(): JSX.Element {
  return (
    <p class="otb-count">
      One season only ·{" "}
      <a class="otb-values" href="/app/dynasty/">
        Dynasty values
      </a>
    </p>
  );
}

interface Drawn {
  readonly card: JSX.Element;
  /** The notes on the card's players as it was drawn. */
  readonly noted: readonly (NoteOut | undefined)[];
}

/** Cards one under the other, a piece at a time (ui/growing.ts). The count of rows drawn
 * so far lives here, so a new piece draws its own cards and nothing above the list again. */
function Cards<T extends { readonly players: readonly BoardPlayer[] }>(props: {
  readonly groups: readonly T[];
  /** Names the list: another position or search starts from the top. */
  readonly list: string;
  readonly notes: NoteActions;
  /** Anything else a drawn card was made from. */
  readonly from: readonly unknown[];
  readonly card: (group: T, at: number) => JSX.Element;
}): JSX.Element {
  const { groups, notes } = props;
  const rows = useGrowing(
    props.list,
    groups.reduce((sum, group) => sum + group.players.length, 0),
  );
  // A drawn card is kept as it is while the next ones come in, and until a note on one of
  // its players changes: a star must not draw every card again.
  const drawn = useMemo(() => new Map<T, Drawn>(), [groups, ...props.from]);
  let before = 0;
  return (
    <>
      {groups.map((group, at) => {
        const inReach = before < rows;
        before += group.players.length;
        if (!inReach) return null;
        const noted = group.players.map((p) => notes.byId.get(p.playerId));
        const kept = drawn.get(group);
        if (kept !== undefined && kept.noted.every((note, i) => note === noted[i]))
          return kept.card;
        const card = props.card(group, at);
        drawn.set(group, { card, noted });
        return card;
      })}
    </>
  );
}

function TierCards(props: {
  readonly tiers: readonly Tier[];
  readonly list: string;
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly searching: boolean;
  readonly between: JSX.Element | null;
}): JSX.Element {
  const { tiers, board, notes, searching, between } = props;
  return (
    <Cards
      groups={tiers}
      list={props.list}
      notes={notes}
      from={[board, searching, between]}
      card={(tier, at) => {
        const next = tiers[at + 1];
        const drawn = (
          <TierCard
            key={at}
            tier={tier}
            next={next?.number === 0 ? undefined : next?.players}
            board={board}
            notes={notes}
            searching={searching}
          />
        );
        if (at !== Math.min(1, tiers.length - 1) || between === null) return drawn;
        return (
          <Fragment key={at}>
            {drawn}
            {between}
          </Fragment>
        );
      }}
    />
  );
}

/** The players in the order they usually go, the person's picks between them. */
function OrderCards(props: {
  readonly players: readonly BoardPlayer[];
  readonly picks: readonly Pick[];
  readonly list: string;
  readonly board: BoardOut;
  readonly notes: NoteActions;
}): JSX.Element {
  const { players, picks, board, notes } = props;
  const blocks = useMemo(() => orderBlocks(players, picks), [players, picks]);
  // Each row's number is its place in this order, counted over every block.
  const starts = blocks.map((_, at) =>
    blocks.slice(0, at).reduce((sum, b) => sum + b.players.length, 0),
  );
  return (
    <Cards
      groups={blocks}
      list={props.list}
      notes={notes}
      from={[board]}
      card={(block, at) => (
        <div key={at} class="otb-tier otb-block" style={{ "--n": block.players.length }}>
          {block.picks.length > 0 && <PickLine picks={block.picks} />}
          {block.unranked && <h3>No usual pick</h3>}
          <ol class="otb-rows">
            {block.players.map((p, i) => (
              <PlayerRow
                key={p.playerId}
                player={p}
                board={board}
                notes={notes}
                place={(starts[at] ?? 0) + i + 1}
                placeName="Place in draft order"
              />
            ))}
          </ol>
        </div>
      )}
    />
  );
}

function TierCard(props: {
  readonly tier: Tier;
  readonly next: readonly BoardPlayer[] | undefined;
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly searching: boolean;
}): JSX.Element {
  const { tier, board, notes } = props;
  const kind = tier.number === 0 ? "otb-tier-out" : `otb-tier-${Math.min(tier.number, 8)}`;
  return (
    <div
      class={`otb-tier ${kind}${isTop(tier) ? " otb-tier-top" : ""}`}
      style={{ "--n": tier.players.length }}
    >
      <TierHead tier={tier} next={props.next} searching={props.searching} />
      <ol class="otb-rows">
        {tier.players.map((p) => (
          <PlayerRow key={p.playerId} player={p} board={board} notes={notes} large={isTop(tier)} />
        ))}
      </ol>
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
      <span class="ot-sr">, </span>
      <span class="otb-tier-size">
        {players.length} player{players.length === 1 ? "" : "s"}
      </span>
      <span class="ot-sr">, </span>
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
  if (value <= 0) return 0;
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
  if (drop < 1) return "";
  const points = drop.toFixed(0);
  return `next tier is ${points} ${points === "1" ? "point" : "points"} lower`;
}

export function GapsView(props: ListProps): JSX.Element {
  const { board, notes } = props;
  const auction = useContext(AuctionContext);
  const by = auction?.prices?.by;
  const keeping = useContext(KeptContext);
  const picks = useContext(DraftLengthContext);
  // Nobody can draft a kept player, whatever he would go for.
  const players = board.players.filter((p) => !keeping.has(bareId(p.playerId)));
  const { sleepers, overvalued } =
    by === undefined ? gaps(players, picks) : priceGaps(players, (p) => by.get(bareId(p.playerId)));
  // Opened before the prices are in: the picks say nothing about an auction.
  if (auction !== null && by === undefined)
    return (
      <section class="ots-card otb-section" data-plain="true" aria-labelledby="otb-sleepers-title">
        <h2 id="otb-sleepers-title">Bargains</h2>
        <p role="status">Prices are on their way.</p>
      </section>
    );
  // An auction compares prices, so only the list's places can be a year out of step.
  if (by === undefined && listIsNewer(board))
    return (
      <section class="ots-card otb-section" data-plain="true" aria-labelledby="otb-sleepers-title">
        <h2 id="otb-sleepers-title">Bargains</h2>
        <p>Bargains show once the {board.standsInFor} projections are out.</p>
      </section>
    );
  return (
    <div class="ots-two">
      <section
        class="ots-card otb-section otb-up"
        data-plain="true"
        aria-labelledby="otb-sleepers-title"
      >
        <h2 id="otb-sleepers-title">
          <span aria-hidden="true">▲ </span>Bargains
        </h2>
        <p class="ots-meaning">
          {by === undefined
            ? "Other managers draft these players well after we would. You can likely wait, or take one a little early and still come out ahead."
            : "Worth bidding more for than he is likely to cost."}
        </p>
        <Rows
          players={sleepers}
          board={board}
          notes={notes}
          empty="No big bargains in this format."
          gapWords={by === undefined}
        />
      </section>
      <section
        class="ots-card otb-section otb-down"
        data-plain="true"
        aria-labelledby="otb-reaches-title"
      >
        <h2 id="otb-reaches-title">
          <span aria-hidden="true">▼ </span>Overpriced
        </h2>
        <p class="ots-meaning">
          {by === undefined
            ? "Other managers take these players well before we would. Let someone else pay the price."
            : "Likely to cost more than he is worth bidding. Let someone else pay it."}
        </p>
        <Rows
          players={overvalued}
          board={board}
          notes={notes}
          empty="Nobody is badly overpriced."
          gapWords={by === undefined}
        />
      </section>
    </div>
  );
}

/** Why there are no moves to show. Moves are counted on Sleeper's days only. */
export function noMovesWords(board: BoardOut): string {
  if (board.picksFrom === "ffc") return "Moves aren't shown for these average picks.";
  const first = board.historyDays > 0 ? "tomorrow" : "in two days";
  return `We compare average picks day by day. The first changes show ${first}.`;
}

export function MoversView(props: ListProps): JSX.Element {
  const { board, notes } = props;
  if (board.adpDays === null && board.picksFrom === "ffc")
    return <p class="ots-card">{noMovesWords(board)}</p>;
  if (board.adpDays === null)
    return (
      <section class="ots-card otb-section" data-plain="true" aria-labelledby="otb-movers-title">
        <h2 id="otb-movers-title">Moving up &amp; down</h2>
        <p>{noMovesWords(board)}</p>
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
          Drafted earlier {days}: news, a new role, hype. Look at them before your leaguemates do.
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
        <p class="ots-meaning">
          Drafted later {days}. Check why before you pass on them or pick them.
        </p>
        <Rows players={falling} board={board} notes={notes} empty="Nobody moved down much." />
      </section>
    </div>
  );
}

export function Rows(
  props: ListProps & {
    readonly players: readonly BoardPlayer[];
    readonly empty: string;
    readonly gapWords?: boolean;
  },
): JSX.Element {
  if (props.players.length === 0) return <p class="otb-empty">{props.empty}</p>;
  return (
    <ol class="otb-rows">
      {props.players.map((p) => (
        <PlayerRow
          key={p.playerId}
          player={p}
          board={props.board}
          notes={props.notes}
          gapWords={props.gapWords}
        />
      ))}
    </ol>
  );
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

/** An auction's prices (`null` while they are on their way, or when they can't be read);
 * the context is `null` outside an auction. */
export interface Auction {
  readonly prices: Prices | null;
  readonly failed: boolean;
  /** Whose money the prices are for, to stand after other words. */
  readonly words: string;
}

export const AuctionContext = createContext<Auction | null>(null);

/** Opens the comparison for a player; `null` where there is none to open. */
export const CompareContext = createContext<((playerId: string) => void) | null>(null);

interface Comparing {
  readonly playerId: string;
  readonly from: HTMLElement | null;
  /** The list it was opened over: another one closes it. */
  readonly board: BoardOut;
}

/** Holds the comparison over the Board's views, so a star set there shows on every row. Its
 * script comes at the first Compare (issue #2065). */
export function CompareHost(props: {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly children: ComponentChildren;
}): JSX.Element {
  const [Sheet, setSheet] = useState<FunctionComponent<CompareBoardProps> | null>(null);
  const [open, setOpen] = useState<Comparing | null>(null);
  const [failed, setFailed] = useState(false);
  const latest = useRef(props.board);
  latest.current = props.board;
  const compare = useCallback((playerId: string): void => {
    setFailed(false);
    // After the player view has closed and handed the focus back to its row.
    setTimeout(() => {
      const at = document.activeElement;
      const from = at instanceof HTMLElement && at !== document.body ? at : null;
      void import("./CompareBoard").then(
        (module) => {
          setSheet(() => module.CompareBoard);
          setOpen({ playerId, from, board: latest.current });
        },
        () => setFailed(true),
      );
    }, 0);
  }, []);
  return (
    <CompareContext.Provider value={compare}>
      {props.children}
      {failed && (
        <p class="otd-problem" role="alert">
          Compare didn't load. Check your internet, then try again.
        </p>
      )}
      {Sheet !== null && open !== null && (
        <Sheet
          board={open.board}
          notes={props.notes}
          playerId={open.playerId}
          from={open.from}
          stale={open.board !== props.board}
          onClose={() => setOpen(null)}
        />
      )}
    </CompareContext.Provider>
  );
}

/** Whether the list is only this season's rookies, for a rookie draft (#1578). */
export const RookiesContext = createContext(false);

/** The players a keeper league has kept, by Sleeper's bare id: still listed, marked and
 * grayed (#1539). */
export const KeptContext = createContext<ReadonlySet<string>>(new Set());

/** What he goes for, on his row: his average pick. In an auction the price is the row's
 * large number, and our value stands here instead. */
function Cost(props: {
  readonly player: BoardPlayer;
  readonly board: BoardOut;
  /** Kept by his team, so he is not up for a pick or a price. */
  readonly kept: boolean;
  /** His usual pick is already said on the row. */
  readonly said?: boolean | undefined;
}): JSX.Element | null {
  const auction = useContext(AuctionContext);
  if (props.said === true) return null;
  if (props.kept) return <span class="otb-badge otb-kept">Kept</span>;
  if (auction !== null) {
    // With no price to lead with, the value is still the large number.
    if (auction.failed && auction.prices === null) return null;
    return (
      <span class="otb-num" title="Our value">
        value {written(props.player.value)}
      </span>
    );
  }
  // No usual draft spot (no rookie has one): nothing to say, rather than a dash.
  if (props.player.adp === null) return null;
  return (
    <span class="otb-num" title="Average draft position">
      <span class="otb-avg">avg </span>pick {roundPick(props.player.adp, props.board.teams)}
    </span>
  );
}

/** His bye on his row; narrow phones leave it to the player view. */
function Bye({ week }: { readonly week: number }): JSX.Element {
  return (
    <span class="otb-bye">
      <span aria-hidden="true">Bye {week}</span>
      <span class="ot-sr">bye week {week}</span>
    </span>
  );
}

/** The big number on a row: our rank, or on My list the person's own place for him. */
function RowNumber(props: {
  readonly place: number | undefined;
  readonly ours: number;
  readonly name?: string | undefined;
}): JSX.Element {
  const { place, name = "Place on my list" } = props;
  return (
    <span class="otb-rank" title={place === undefined ? "Rank by our value" : name}>
      {place ?? props.ours}
    </span>
  );
}

/** "Usually 2.07, we'd take him 7.03" */
function GapLine(props: {
  readonly player: BoardPlayer;
  readonly teams: number;
  readonly shown: boolean | undefined;
}) {
  const { player, teams } = props;
  if (props.shown !== true || player.adp === null) return null;
  return (
    <span class="otb-gapline">
      Usually {roundPick(player.adp, teams)}, we'd take him {roundPick(player.valueRank, teams)}
    </span>
  );
}

/** Our rank by value, where the row's big number is something else. */
function OurRank(props: {
  readonly place: number | undefined;
  readonly ours: number;
}): JSX.Element | null {
  if (props.place === undefined) return null;
  return <span class="otb-ours">our {ordinal(props.ours)}</span>;
}

export function PlayerRow(props: {
  readonly player: BoardPlayer;
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly large?: boolean;
  /** Say a plain Target too (My list). */
  readonly sayTag?: boolean;
  /** His place on My list: the row's number then, and our rank goes in the small line. */
  readonly place?: number;
  /** What `place` counts, for its number's title; My list when not said. */
  readonly placeName?: string;
  /** Say where he usually goes and where we'd take him (Bargains and Overpriced). */
  readonly gapWords?: boolean | undefined;
  /** Stands under the row. */
  readonly children?: ComponentChildren;
}): JSX.Element {
  const { player, board, notes } = props;
  const [editing, setEditing] = useState(false);
  const kept = useContext(KeptContext).has(bareId(player.playerId));
  const auction = useContext(AuctionContext);
  const picks = useContext(DraftSpotContext)?.picks;
  const compare = useContext(CompareContext);
  const note = notes.byId.get(player.playerId);
  const top = Math.max(1, ...board.players.map((p) => p.value));
  const write = (): void => {
    setEditing(true);
    // After the view has closed and handed focus back.
    setTimeout(() => document.getElementById(noteFieldId(player.playerId))?.focus(), 0);
  };
  const done = (): void => setEditing(false);
  return (
    <li
      class="otb-row ot-taps"
      data-kept={kept ? "true" : undefined}
      style={{ "--team": kept ? "var(--ot-muted)" : teamWash(player.team) }}
    >
      <RowNumber place={props.place} ours={player.valueRank} name={props.placeName} />
      <Tap
        player={{ ...player, facts: boardFacts(player, board, write, auction, picks, compare) }}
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
          {player.bye !== null && <Bye week={player.bye} />}
          {player.injury !== null && (
            <StatusTag
              status={player.injury}
              about={listedOut(player) ? injuryText(player) : undefined}
              season={board.standsInFor === null ? null : board.season}
            />
          )}
          <Points player={player} />
          <Cost player={player} board={board} kept={kept} said={props.gapWords} />
          <OurRank place={props.place} ours={player.valueRank} />
        </span>
        <Badges
          player={player}
          days={board.adpDays}
          note={note}
          kept={kept}
          sayTag={props.sayTag}
        />
        <GapLine player={player} teams={board.teams} shown={props.gapWords} />
        {note !== undefined && note.note !== "" && <span class="otb-note">“{note.note}”</span>}
      </span>
      <Lead player={player} top={top} kept={kept} />
      <RowStar player={player} note={note} />
      <NoteButton
        player={player}
        noted={note !== undefined}
        editing={editing}
        onClick={() => setEditing(!editing)}
      />
      {editing && <NoteEditor player={player} note={note} onSave={notes.save} onDone={done} />}
      {props.children}
    </li>
  );
}

/** His projected points; the badge of the person's own call says both numbers instead. */
function Points({ player }: { readonly player: BoardPlayer }): JSX.Element | null {
  if (player.call !== undefined) return null;
  return (
    <span class="otb-num otb-pts" title="Projected points">
      {player.points.toFixed(0)} pts
    </span>
  );
}

function Badges(props: {
  readonly player: BoardPlayer;
  readonly days: number | null;
  readonly note: NoteOut | undefined;
  readonly kept: boolean;
  readonly sayTag?: boolean | undefined;
}): JSX.Element {
  const { player, note } = props;
  const auction = useContext(AuctionContext) !== null;
  const noGap = auction || props.kept;
  const picks = useContext(DraftLengthContext);
  const tagged = player.label === "sleeper" ? isBargain(player) : isOverpriced(player, picks);
  const gap = noGap ? "" : gapText(player);
  const move = changeText(player, props.days);
  const rising = (player.adpChange ?? 0) > 0;
  return (
    <span class="otb-badges">
      <CallBadge player={player} />
      {!noGap && tagged && (
        <span class={`otb-badge otb-${player.label}`} title={gap}>
          {player.label === "sleeper" ? "▲ Bargain" : "▼ Overpriced"}
          <span class="otb-sr">: {gap}</span>
        </span>
      )}
      {move !== "" && (
        <span class={`otb-badge ${rising ? "otb-rise" : "otb-fall"}`}>
          {rising ? "↑" : "↓"} {move}
        </span>
      )}
      <TagChip note={note} always={props.sayTag === true} />
    </span>
  );
}

/** His value, as a number and a bar against the top player's. */
function Lead(props: {
  readonly player: BoardPlayer;
  readonly top: number;
  readonly kept: boolean;
}): JSX.Element {
  const { player, top, kept } = props;
  const auction = useContext(AuctionContext);
  if (auction === null || kept || (auction.failed && auction.prices === null))
    return <Value player={player} top={top} />;
  return (
    <span class="otb-val">
      <PriceTag auction={auction} player={player} />
    </span>
  );
}

function Value({ player, top }: { readonly player: BoardPlayer; readonly top: number }) {
  const words = `Value ${written(player.value, 1)} (the top player is ${written(top)})`;
  return (
    <span class="otb-val" title={words}>
      <span class="otb-valnum">
        <small>value </small>
        {written(player.value)}
      </span>
      <span class="otb-bar" aria-hidden="true">
        <i style={{ width: `${barPercent(player.value, top)}%` }} />
      </span>
    </span>
  );
}

/** The star, told of this player's note alone: a press elsewhere draws nothing here. */
export function RowStar(props: {
  readonly player: BoardPlayer;
  readonly note: NoteOut | undefined;
}): JSX.Element {
  const { player, note } = props;
  const mine = useMemo(
    () => new Map(note === undefined ? [] : [[player.playerId, note]]),
    [player.playerId, note],
  );
  return (
    <TagsContext.Provider value={mine}>
      <Star playerId={player.playerId} name={player.name} />
    </TagsContext.Provider>
  );
}

/** The note's tag, said on the row. A plain Target is what the pressed star already says. */
export function TagChip(props: {
  readonly note: NoteOut | undefined;
  readonly always: boolean;
}): JSX.Element | null {
  const { note, always } = props;
  if (!note?.tag || (!always && note.tag === STAR_TAG && note.note === "")) return null;
  return <span class={`otb-badge otb-tag-${note.tag}`}>{TAG_LABEL[note.tag]}</span>;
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
