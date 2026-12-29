/** Whether the draft night plan card is folded: kept, so it stays folded. */
import { useState } from "preact/hooks";

import type { TextStore } from "../../dashboard/remembered";

const FOLDED = "ot:plan-folded";

export function useFold(storage: TextStore): readonly [boolean, () => void] {
  const [folded, setFolded] = useState(() => storage.getItem(FOLDED) === "1");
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
