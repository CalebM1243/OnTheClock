/** "Add to plan" in a player's view before the draft: the same plan as the Board's. Its
 * script comes only when a view opens. */
import type { ComponentProps, JSX } from "preact";

import { AddToPlan } from "../board/plan/AddToPlan";
import { PLAN_TO_CSS } from "../board/plan/to.styles";

export type AroundPlanProps = ComponentProps<typeof AddToPlan>;

export function AroundPlan(props: AroundPlanProps): JSX.Element {
  return (
    <>
      <style>{PLAN_TO_CSS}</style>
      <AddToPlan {...props} />
    </>
  );
}
