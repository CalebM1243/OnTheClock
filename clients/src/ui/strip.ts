/** The panel as a strip beside a draft room: as narrow as a phone on a wide screen, so what
 * a phone folds to a line starts folded there too. */
import { createContext } from "preact";
import { useContext } from "preact/hooks";

import { isNarrowScreen } from "./narrow";

export const StripContext = createContext(false);

/** A phone-width screen, or the strip. */
export function useNarrow(): boolean {
  return useContext(StripContext) || isNarrowScreen();
}
