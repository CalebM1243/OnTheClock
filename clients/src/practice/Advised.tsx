/** The button under the panel that takes the player the panel advises: in a snake draft
 * "Draft <name>", in an auction "Put up <name>" (paying up to what the panel says he is
 * worth). It names the panel's own first choice, so it shows only on the person's turn. */
import type { JSX } from "preact";
import { useEffect, useRef } from "preact/hooks";

import type { PanelView } from "../core/view";
import { toTurnLine } from "./place";
import { makePick, nominate, type Answer, type Client, type PracticeState } from "./load";

/** The platform's player id, from the key advice uses ("sleeper:4046" is "4046"). */
export function practiceId(playerId: string): string {
  return playerId.startsWith("sleeper:") ? playerId.slice("sleeper:".length) : playerId;
}

interface Advised {
  readonly playerId: string;
  readonly name: string;
  /** What to pay at most in an auction. */
  readonly most: number;
}

/** The panel's first choice for the person's turn, if it has one. */
export function advisedPlayer(
  view: PanelView,
  draft: PracticeState,
  boardPicks: number | null,
): Advised | null {
  if (draft.complete) return null;
  const advice = view.advice;
  // The page hears of a pick before the panel does: until the panel's board and advice
  // are for the board the page shows, its first choice may be a player just taken.
  // Nor while the server's whole-draft check may still replace the first choice: the
  // name must not change under the finger.
  if (advice.status !== "ready" || !advice.fresh || advice.checking) return null;
  if (boardPicks !== draft.picksMade) return null;
  const auction = draft.auction;
  if (auction === null) {
    const best = advice.best;
    if (!draft.yourTurn || best === null) return null;
    return { playerId: practiceId(best.playerId), name: best.name, most: 0 };
  }
  if (auction.phase !== "nominate" || advice.auction === null) return null;
  const row = advice.auction.nominate[0] ?? advice.auction.putUp[0] ?? advice.auction.rows[0];
  if (row === undefined) return null;
  const most = Math.max(1, Math.min(row.bidUpTo, auction.maxBid));
  return { playerId: practiceId(row.playerId), name: row.name, most };
}

export function AdvisedButton(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly view: PanelView;
  /** How many picks the panel's board holds (null: no board yet). */
  readonly boardPicks: number | null;
  readonly busy: boolean;
  readonly onSend: (call: () => Promise<Answer<PracticeState>>) => void;
}): JSX.Element | null {
  const advised = advisedPlayer(props.view, props.draft, props.boardPicks);
  const shown = advised !== null;
  const pressed = useRef(false);
  // The button keeps focus while its pick is sent (a second press does nothing), so after an
  // error it can be pressed again. Once the pick is made it goes away: focus goes to the
  // turn line, not to the top of the page. Nothing moves focus when the person is somewhere else (the search
  // box), or when the button comes back for the next turn.
  useEffect(() => {
    if (!shown) return undefined;
    return () => {
      if (pressed.current) toTurnLine();
      pressed.current = false;
    };
  }, [shown]);
  // The answer is in and the button is still here: the pick failed, and that press is over.
  useEffect(() => {
    if (!props.busy) pressed.current = false;
  }, [props.busy]);
  if (advised === null) return null;
  const { api, draft } = props;
  const verb = draft.auction === null ? "Draft" : "Put up";
  const call = (): Promise<Answer<PracticeState>> =>
    draft.auction === null
      ? makePick(api, draft.draftId, advised.playerId)
      : nominate(api, draft.draftId, advised.playerId, advised.most);
  return (
    <div class="otp-advised">
      <button
        type="button"
        aria-disabled={props.busy}
        onClick={() => {
          if (props.busy) return;
          pressed.current = true;
          props.onSend(call);
        }}
      >
        {verb} {advised.name}
      </button>
    </div>
  );
}
