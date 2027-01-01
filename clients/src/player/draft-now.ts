/** What the draft shows now, for a player view opened in it (#3150): the view draws outside
 * the panel, so the page hands it the panel's board and advice. No request is made. */
import { createContext } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { DraftState } from "../core/state";
import type { PanelView } from "../core/view";
import { StarContext, TagsContext, type OnStar } from "../ui/tags";
import type { PlayerTag } from "../core/tags";

export interface DraftNow {
  readonly view: PanelView;
  readonly state: DraftState;
  /** Given by a practice draft. */
  readonly practice?: boolean;
  /** Takes him, in a practice draft on the person's turn; else absent. */
  readonly take?: ((playerId: string) => void) | undefined;
  /** The panel's tags and star, for the view's own star. */
  readonly tags?: ReadonlyMap<string, PlayerTag>;
  readonly onStar?: OnStar | null;
}

export interface NowStore {
  readonly get: () => DraftNow | null;
  readonly set: (now: DraftNow) => void;
  readonly subscribe: (heard: (now: DraftNow | null) => void) => () => void;
}

export function makeNowStore(): NowStore {
  let held: DraftNow | null = null;
  const heard = new Set<(now: DraftNow | null) => void>();
  return {
    get: () => held,
    set: (now) => {
      held = now;
      for (const one of heard) one(held);
    },
    subscribe: (one) => {
      heard.add(one);
      return () => void heard.delete(one);
    },
  };
}

export const DraftNowContext = createContext<NowStore | null>(null);

/** Drawn by the page under the panel, inside its stars; it draws nothing. */
export function KeepDraft(props: DraftNow): null {
  const store = useContext(DraftNowContext);
  const tags = useContext(TagsContext);
  const onStar = useContext(StarContext);
  useEffect(() => store?.set({ ...props, tags, onStar }));
  return null;
}

export function useDraftNow(): DraftNow | null {
  const store = useContext(DraftNowContext);
  const [now, setNow] = useState(() => store?.get() ?? null);
  useEffect(() => store?.subscribe(setNow), [store]);
  return now;
}
