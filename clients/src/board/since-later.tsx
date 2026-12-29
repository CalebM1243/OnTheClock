/** "Since you last looked", fetched after the page is drawn. */
import type { ComponentProps, JSX } from "preact";

import { part } from "../site/later";
import type { SinceLooked } from "./SinceLooked";

const code = part(
  "since",
  () => import("./SinceLooked"),
  (module) => module.SINCE_CSS,
  <></>,
);

export function SinceLookedLater(props: ComponentProps<typeof SinceLooked>): JSX.Element {
  const it = code.useIt("what changed");
  return it.here === null ? it.wait : <it.here.SinceLooked {...props} />;
}
