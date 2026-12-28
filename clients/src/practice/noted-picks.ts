/** Notes each of your turns in a practice draft, for its report (issue #2466). */
import { useEffect, useRef } from "preact/hooks";

import type { DraftStore } from "../core/state";
import { noteMyPicks } from "../dashboard/pick-note-taker";
import { pickNoteStore } from "../dashboard/pick-notes";

/** `auto`: the computer is picking for you, so nothing new is noted. */
export function useNotedPicks(
  store: DraftStore,
  draftId: string,
  slot: number | null,
  auto: boolean,
): void {
  const skip = useRef(auto);
  skip.current = auto;
  useEffect(() => {
    const storage = pickNoteStore();
    if (storage === null) return undefined;
    const note = (): void => {
      if (!skip.current) noteMyPicks(storage, store.state, draftId, slot);
    };
    note();
    return store.subscribe(note);
  }, [store, draftId, slot]);
}
