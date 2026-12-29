/** "Add to plan", fetched when a player's view is opened on the Board. */
import type { ComponentChildren, ComponentProps, JSX } from "preact";

import { PlanAdd } from "../player/plan-add";

import { part } from "../site/later";
import type { AddToPlan } from "./plan/AddToPlan";

const code = part(
  "plan-add",
  () => import("./plan/AddToPlan"),
  () => "", // its styles are the board's
);

export function AddToPlanLater(props: ComponentProps<typeof AddToPlan>): JSX.Element | null {
  const it = code.useIt("your plan");
  return it.here === null ? null : <it.here.AddToPlan {...props} />;
}

/** Gives every player view under it an "Add to plan". */
export function PlanAdding(
  props: Omit<ComponentProps<typeof AddToPlan>, "player"> & {
    readonly children: ComponentChildren;
  },
): JSX.Element {
  const { children, ...at } = props;
  return (
    <PlanAdd.Provider value={(player) => <AddToPlanLater player={player} {...at} />}>
      {children}
    </PlanAdd.Provider>
  );
}
