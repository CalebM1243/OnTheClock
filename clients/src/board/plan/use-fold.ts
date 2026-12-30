/** Whether the draft night plan card is folded: kept, so it stays folded. */
import { useState } from "preact/hooks";

import type { TextStore } from "../../dashboard/remembered";

const FOLDED = "ot:plan-folded";

/** `short`: how it starts on a short screen, until the person folds or opens it. */
export function useFold(storage: TextStore, short = false): readonly [boolean, () => void] {
  const [folded, setFolded] = useState(() => {
    const kept = storage.getItem(FOLDED);
    return kept === null ? short && isShort() : kept === "1";
  });
  const fold = (): void => {
    setFolded(!folded);
    try {
      storage.setItem(FOLDED, folded ? "0" : "1");
    } catch {
      // Not remembered, then.
    }
  };
  return [folded, fold];
}

/** A phone with the browser's own bars showing. */
const isShort = (): boolean =>
  typeof window.matchMedia === "function" && window.matchMedia("(max-height: 700px)").matches;
