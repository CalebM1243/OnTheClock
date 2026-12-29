/** "Add to plan" for an auction, fetched only in one. */
import type { ComponentProps, JSX } from "preact";

import { part } from "../../site/later";
import type { AddToSpot } from "./AddToSpot";

const code = part(
  "plan-add-spot",
  () => import("./AddToSpot"),
  () => "", // its styles are those of "Add to plan"
);

export function AddToSpotLater(props: ComponentProps<typeof AddToSpot>): JSX.Element | null {
  const it = code.useIt("your plan");
  return it.here === null ? null : <it.here.AddToSpot {...props} />;
}
