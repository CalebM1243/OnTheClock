import { useEffect, useState } from "preact/hooks";

import { currentChoice, onChoice } from "../site/theme";
import type { PanelTheme } from "./Panel";

/** The website's colour choice for the panel drawn inside our own pages: "light", "dark",
 * or nothing when it is "Same as device". Follows the switch without a reload. */
export function useSiteTheme(): PanelTheme | undefined {
  const [choice, setChoice] = useState(currentChoice());
  useEffect(() => onChoice(setChoice), []);
  return choice === "device" ? undefined : choice;
}
