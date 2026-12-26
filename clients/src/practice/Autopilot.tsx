/** "Finish for me": takes the panel's own first choice on every turn, one call at a time,
 * until the draft is over or the person presses Stop. "Skip ahead", in an auction, passes on
 * players until one is within reach. It draws nothing itself: the board's toolbar has the
 * buttons. The server does the work of a normal draft, only sooner. */
import { useEffect, useRef } from "preact/hooks";

import type { PanelView } from "../core/view";
import { advisedPlayer } from "./Advised";
import { bareId } from "../core/player-id";
import { makePick, nominate, placeBid, type Answer, type Client, type PracticeState } from "./load";

/** Between two calls: under the server's limit of requests a minute, with room to spare. */
export const PACE_MS = 400;
/** With no number for the player up, one may still be on its way: wait this long. */
export const NO_NUMBER_MS = 2_000;
/** With no advice to follow for this long, it stops and says so. */
export const GIVE_UP_MS = 30_000;
export const GAVE_UP = "No top pick came in time, so it stopped. Make this one yourself.";

/** What the panel says to bid for the player up now (0: let him go), or null while its
 * answer is not for him yet. */
export function advisedBid(view: PanelView, draft: PracticeState): number | null {
  const { auction } = draft;
  const block = auction?.block ?? null;
  const said = view.advice.auction?.onBlock ?? null;
  if (auction === null || auction.phase !== "bid" || block === null || said === null) return null;
  if (view.advice.status !== "ready" || !view.advice.fresh) return null;
  if (bareId(said.playerId) !== block.playerId) return null;
  return said.verdict === "letGo" ? 0 : Math.min(said.bidUpTo ?? 0, auction.maxBid);
}

export type Mode = "finish" | "skip";

/** The player up can be won for what he is worth to the person: the most to bid on him is
 * at least what he will likely go for. (The panel names a most to bid for nearly everyone,
 * so having one is no reason to stop.) No likely price: he is worth a look. */
export function withinReach(view: PanelView, draft: PracticeState): boolean {
  const most = advisedBid(view, draft);
  const price = view.advice.auction?.onBlock?.likelyPrice ?? null;
  return most !== null && most > 0 && (price === null || most >= price);
}

function numberless(view: PanelView): boolean {
  const said = view.advice.auction?.onBlock ?? null;
  return said !== null && said.bidUpTo === null && said.likelyPrice === null;
}

export interface Move {
  /** One for each turn: the same turn is never played twice. */
  readonly key: string;
  /** Null: nothing to send, it is the person's own turn again. */
  readonly call: (() => Promise<Answer<PracticeState>>) | null;
  readonly after?: number;
}

/** Skipping ahead: a pass, or the end of it. `from`: the sale it was started at, whose
 * player is passed on whatever the panel says. */
export function nextSkip(
  api: Client,
  view: PanelView,
  draft: PracticeState,
  boardPicks: number | null,
  from: number,
): Move | null {
  const { draftId, picksMade, auction } = draft;
  if (draft.complete || auction === null) return null;
  const over: Move = { key: `${picksMade} over`, call: null, after: 0 };
  if (auction.phase === "nominate") return over;
  if (auction.phase !== "bid") return null;
  const pass: Move = { key: `${picksMade} pass`, call: () => placeBid(api, draftId, 0) };
  if (picksMade === from) return pass;
  if (boardPicks !== picksMade || advisedBid(view, draft) === null) return null;
  if (withinReach(view, draft)) return over;
  return numberless(view) ? { ...pass, after: NO_NUMBER_MS } : pass;
}

export function nextMove(
  api: Client,
  view: PanelView,
  draft: PracticeState,
  boardPicks: number | null,
): Move | null {
  const { draftId, picksMade } = draft;
  if (draft.complete) return null;
  if (draft.auction?.phase === "bid") {
    const most = boardPicks === picksMade ? advisedBid(view, draft) : null;
    return most === null
      ? null
      : {
          key: `${picksMade} bid`,
          call: () => placeBid(api, draftId, most),
          ...(numberless(view) ? { after: NO_NUMBER_MS } : {}),
        };
  }
  const player = advisedPlayer(view, draft, boardPicks);
  if (player === null) return null;
  return {
    key: `${picksMade} pick`,
    call: () =>
      draft.auction === null
        ? makePick(api, draftId, player.playerId)
        : nominate(api, draftId, player.playerId, player.most),
  };
}

export function Autopilot(props: {
  readonly api: Client;
  /** Null: off. */
  readonly mode: Mode | null;
  /** The sale "Skip ahead" was pressed at. */
  readonly from: number;
  readonly draft: PracticeState;
  readonly view: PanelView;
  readonly boardPicks: number | null;
  readonly busy: boolean;
  readonly onSend: (call: () => Promise<Answer<PracticeState>>) => void;
  readonly onStop: (why: string) => void;
  readonly onArrive: () => void;
}): null {
  const { mode, draft, busy } = props;
  const on = mode !== null;
  const given = [props.api, props.view, draft, props.boardPicks] as const;
  const move =
    mode === null ? null : mode === "skip" ? nextSkip(...given, props.from) : nextMove(...given);
  const latest = useRef({ move, ...props });
  latest.current = { move, ...props };
  const played = useRef<string | null>(null);
  useEffect(() => {
    if (!on) played.current = null;
  }, [on]);
  const key = move?.key ?? null;
  const after = move?.after ?? PACE_MS;
  useEffect(() => {
    if (key === null || busy || key === played.current) return undefined;
    const timer = setTimeout(() => {
      const now = latest.current;
      if (now.mode === null || now.busy || now.move?.key !== key) return;
      played.current = key;
      if (now.move.call === null) now.onArrive();
      else now.onSend(now.move.call);
    }, after);
    return () => clearTimeout(timer);
  }, [key, busy, after]);
  const { picksMade, complete } = draft;
  useEffect(() => {
    if (!on || complete) return undefined;
    const timer = setTimeout(() => latest.current.onStop(GAVE_UP), GIVE_UP_MS);
    return () => clearTimeout(timer);
  }, [on, complete, picksMade]);
  return null;
}
