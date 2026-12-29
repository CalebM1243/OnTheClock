/** The My plan view, fetched when it is opened. */
import type { ComponentProps, JSX } from "preact";

import { part } from "../site/later";
import type { PlanView } from "./plan/PlanView";

const code = part(
  "plan",
  () => import("./plan/PlanView"),
  () => "", // its styles are the board's
);

export function PlanLater(props: ComponentProps<typeof PlanView>): JSX.Element {
  const it = code.useIt("your plan");
  return it.here === null ? it.wait : <it.here.PlanView {...props} />;
}
