/** The panel wired to a store: it follows the store's state and ticks once a second
 * while it is shown, so the clock estimate moves. */
import type { ComponentChildren, JSX } from "preact";
import { useTurnSignal, type TurnSignalOptions } from "./TurnAlert";
import { useEffect, useRef, useState } from "preact/hooks";

import type { AvailabilityReport, DraftSnapshot } from "../core/api.gen";
import type { FinderState } from "../core/finder";
import { rememberUsual, type UsualPicks } from "../core/since";
import type { DraftState, DraftStore } from "../core/state";
import {
  buildView,
  type ByHandOffer,
  type LastBid,
  type PanelView,
  type Refind,
} from "../core/view";
import { shownLeagueName } from "../core/turn-signal";
import type { PlayerTag } from "../core/tags";
import {
  Panel,
  Pill,
  type PanelBoard,
  type PanelTheme,
  type SayPresence,
  type TabId,
  type OtherDraftLine,
} from "./Panel";
import { SpokenLine } from "./spoken";
import { StarContext, TagsContext } from "./tags";
import { useStars, type SaveTag } from "./useStars";

export interface LivePanelProps {
  /** Another of the person's drafts to mention at this time, with the way there. */
  readonly otherDraft?: (now: number) => OtherDraftLine | null;
  readonly store: DraftStore;
  readonly slot: number | null;
  /** Said above the board, with the board's own notices. */
  readonly notice?: string | null;
  readonly collapsed?: boolean;
  /** Light or dark when the person chose one; left out, the device decides. */
  readonly theme?: PanelTheme | undefined;
  /** An ESPN draft being looked for again after a restart, or given up on. */
  readonly refind?: Refind | null;
  /** In a practice auction: what the person bid on the player sold last. */
  readonly lastBid?: LastBid | null;
  readonly onChooseSlot: (slot: number) => void;
  /** Looking up which team is the person's: the picker waits instead of asking. */
  readonly findingTeam?: boolean;
  readonly onSayPresence?: SayPresence;
  readonly onRetry: () => void;
  readonly onCopyDiagnostics?: () => Promise<boolean>;
  readonly onCollapse?: (collapsed: boolean) => void;
  readonly onOpenSettings?: () => void;
  /** Where "Go on by hand" leads (the Practice page, from this draft). Left out: no button. */
  readonly onGoByHand?: (offer: ByHandOffer) => void;
  /** The page's draft board (the dashboard's; the extension has none). */
  readonly board?: (snapshot: DraftSnapshot, slot: number | null, usual: UsualPicks) => PanelBoard;
  readonly initialTab?: TabId;
  readonly initialFinder?: FinderState;
  /** The person's prep-board tags, shown as badges next to players. Undefined until they
   * have been read: no stars until then. */
  readonly tags?: ReadonlyMap<string, PlayerTag> | undefined;
  /** Saves a tag, for the star that puts a player on "My list". Left out (the panel in a
   * draft room, a signed-out page): no stars, and the list is what the prep board gave. */
  readonly saveTag?: SaveTag | undefined;
  /** Stars the host page holds itself, so its own list and the panel stay in step. */
  readonly stars?: ReturnType<typeof useStars> | undefined;
  /** The keeper page's address, for the hint before a keeper league's draft. */
  readonly keepersPage?: string;
  /** The League page's address, for the way on from the draft report. */
  readonly teamPage?: string;
  /** The panel is the whole page (the dashboard): a computer's width gets columns. */
  readonly wholePage?: boolean;
  /** The website's live draft (not the panel in a draft room, nor practice): the header
   * and tab title name the league, and the way out is an arrow called "Your drafts". */
  readonly ownPage?: boolean;
  /** Passed to the panel: what waiting costs at each position. */
  readonly waitCosts?: boolean;
  /** Drawn in the panel's header (the website's "Keep on top"). */
  readonly headExtra?: ComponentChildren;
  /** Drawn right under the panel, from the view it shows (the practice page's button
   * that takes the advised player). */
  readonly below?: (view: PanelView, state: DraftState) => ComponentChildren;
  /** What stands inside the panel, under the advice (the person's own plan). */
  readonly underAdvice?: (view: PanelView, state: DraftState) => ComponentChildren;
  /** The tab title says when it is the person's turn, with a buzz and sound if they ask.
   * Left out (the extension, on the draft room's own page): nothing of the kind. */
  readonly turnSignal?: TurnSignalOptions;
  /** For tests and still pictures: the time to show instead of the real one. */
  readonly now?: () => number;
}

/** How long the board has to stay behind before "Go on by hand" is offered: a short gap
 * mends itself, and the offer must not come and go. */
export const BEHIND_BEFORE_OFFER_MS = 20_000;

/** True once the board has been behind for the whole wait (counted in the panel's clock). */
function useBehindFor(behind: boolean, time: number): boolean {
  const since = useRef<number | null>(null);
  if (!behind) since.current = null;
  else since.current ??= time;
  return since.current !== null && time - since.current >= BEHIND_BEFORE_OFFER_MS;
}

/** The view as shown: with the page's own notice, and the offer to go on by hand only once
 * the board has been behind long enough. */
function shownView(
  built: PanelView,
  waited: boolean,
  notice: string | null | undefined,
): PanelView {
  const shown = waited ? built : { ...built, byHand: null };
  return notice ? { ...shown, notices: [notice, ...shown.notices] } : shown;
}

/** Folding and unfolding swap one control for the other. When the person did it from the
 * panel's own button, focus goes to the other control (`goTo` says which, just before the
 * change); it never moves otherwise, because a turn starting must not take focus from the
 * draft room. `line` goes on an element beside the panel, to find the controls from. */
function useFoldFocus(
  folded: boolean,
  onCollapse: ((collapsed: boolean) => void) | undefined,
): {
  readonly line: { current: HTMLDivElement | null };
  readonly fold: (() => void) | undefined;
  readonly unfold: (() => void) | undefined;
} {
  const line = useRef<HTMLDivElement | null>(null);
  const next = useRef<"pill" | "fold" | null>(null);
  useEffect(() => {
    const control = next.current;
    next.current = null;
    if (control === null) return;
    line.current?.parentNode?.querySelector<HTMLElement>(`[data-otc-focus="${control}"]`)?.focus();
  }, [folded]);
  const change = (to: boolean, control: "pill" | "fold") => () => {
    next.current = control;
    onCollapse?.(to);
  };
  return {
    line,
    fold: onCollapse === undefined ? undefined : change(true, "pill"),
    unfold: onCollapse === undefined ? undefined : change(false, "fold"),
  };
}

/** The view for this state and time, with the page's notice and the by-hand offer's wait. */
function useShownView(state: DraftState, time: number, props: LivePanelProps): PanelView {
  const built = buildView(state, props.slot, time, props.refind ?? null, props.lastBid ?? null);
  return shownView(built, useBehindFor(built.boardBehind, time), props.notice);
}

export function LivePanel(props: LivePanelProps): JSX.Element {
  const { store } = props;
  const now = props.now ?? Date.now;
  const [state, setState] = useState(store.state);
  const [time, setTime] = useState(now());
  useEffect(() => {
    setState(store.state);
    setTime(now());
    // The clock is read again with each change, so a countdown counted from the moment
    // a status came does not start up to a second long.
    return store.subscribe((next) => {
      setState(next);
      setTime(now());
    });
  }, [store, now]);
  useEffect(() => {
    const timer = setInterval(() => setTime(now()), 1000);
    return () => clearInterval(timer);
  }, [now]);
  const view = useShownView(state, time, props);
  const league = namedLeague(props.ownPage, view);
  const tellMe = useTurnSignal(view, props.turnSignal, league);
  const onCollapse = props.onCollapse;
  const folded = Boolean(props.collapsed && onCollapse);
  const { line, fold, unfold } = useFoldFocus(folded, onCollapse);
  const spoken = <SpokenLine view={view} lineRef={line} />;
  const own = useStars(props.tags, props.saveTag);
  const stars = props.stars ?? own;
  const usual = useUsual(state.report, props.board !== undefined);
  // One shape folded or open, so the message line stays the same element across a fold (a
  // new one would be born with its text, and often be skipped).
  return (
    <TagsContext.Provider value={stars.tags}>
      <StarContext.Provider value={stars.onStar}>
        {spoken}
        {folded && unfold ? (
          <Pill view={view} theme={props.theme} onExpand={unfold} />
        ) : (
          <>
            <Panel
              view={offerAnother(view, props.ownPage)}
              theme={props.theme}
              onChooseSlot={props.onChooseSlot}
              findingTeam={Boolean(props.findingTeam)}
              wholePage={Boolean(props.wholePage)}
              waitCosts={Boolean(props.waitCosts)}
              onRetry={props.onRetry}
              {...(props.onCopyDiagnostics ? { onCopyDiagnostics: props.onCopyDiagnostics } : {})}
              {...(props.onSayPresence ? { onSayPresence: props.onSayPresence } : {})}
              {...(fold ? { onCollapse: fold } : {})}
              {...(props.onOpenSettings ? { onOpenSettings: props.onOpenSettings } : {})}
              clockExtra={tellMe}
              headExtra={props.headExtra}
              {...ownPageProps(props, league, time)}
              {...(props.onGoByHand ? { onGoByHand: props.onGoByHand } : {})}
              {...boardProps(props, state, usual)}
              {...(props.initialTab ? { initialTab: props.initialTab } : {})}
              {...(props.initialFinder ? { initialFinder: props.initialFinder } : {})}
              {...linkProps(props)}
              underAdvice={props.underAdvice?.(view, state)}
            />
            {props.below?.(view, state)}
          </>
        )}
      </StarContext.Provider>
    </TagsContext.Provider>
  );
}

/** The league's name, on the page that says it (the website's live draft). */
function namedLeague(ownPage: boolean | undefined, view: PanelView): string | null {
  return ownPage ? shownLeagueName(view.league) : null;
}

/** What only the website's live draft puts on the panel. */
function ownPageProps(
  props: Pick<LivePanelProps, "ownPage" | "otherDraft">,
  league: string | null,
  time: number,
): { ownPage?: boolean; leagueName?: string; other?: OtherDraftLine } {
  const other = props.otherDraft?.(time) ?? null;
  return {
    ...(other === null ? {} : { other }),
    ...(props.ownPage ? { ownPage: true } : {}),
    ...(league === null ? {} : { leagueName: league }),
  };
}

/** On the website, a draft that can't be found leads back to the link box first (#1194). */
function offerAnother<V extends PanelView>(view: V, ownPage: boolean | undefined): V {
  const { connection } = view;
  if (!ownPage || connection.chooseAnother !== true) return view;
  return {
    ...view,
    connection: {
      ...connection,
      detail:
        "We can't find this draft, or your team isn't in it. Check the link and enter it again. For ESPN, open the draft room on your computer first.",
      needsSettings: true,
      settingsLabel: "Choose another draft",
    },
  };
}

/** The pages the panel links to, on the website. */
function linkProps(props: Pick<LivePanelProps, "keepersPage" | "teamPage">): {
  keepersPage?: string;
  teamPage?: string;
} {
  return {
    ...(props.keepersPage ? { keepersPage: props.keepersPage } : {}),
    ...(props.teamPage ? { teamPage: props.teamPage } : {}),
  };
}

/** The draft board, once there is a draft and on a page that has one. */
function boardProps(
  props: Pick<LivePanelProps, "board" | "slot">,
  state: DraftState,
  usual: UsualPicks,
): { board?: PanelBoard } {
  const snapshot = state.live?.snapshot ?? null;
  if (props.board === undefined || snapshot === null) return {};
  return { board: props.board(snapshot, props.slot, usual) };
}

const NO_USUAL: UsualPicks = new Map();

/** Every usual pick the reports have named while this panel was open: a player's number
 * is gone from the reports once he is taken, which is when "12 picks early" needs it. A
 * page without a board keeps nothing. */
function useUsual(report: AvailabilityReport | null, wanted: boolean): UsualPicks {
  const kept = useRef<UsualPicks>(NO_USUAL);
  if (wanted) kept.current = rememberUsual(kept.current, report);
  return kept.current;
}
