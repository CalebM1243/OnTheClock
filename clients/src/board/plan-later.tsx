/** The My plan view, fetched when it is opened. */
import type { ComponentProps, JSX } from "preact";

import { part } from "../site/later";
import type { MoneyView } from "./plan/MoneyView";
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

/** The same for an auction, whose plan is money (#3002). */
const money = part(
  "plan-money",
  () => import("./plan/MoneyView"),
  (it) => it.MONEY_CSS,
);

export function MoneyLater(props: ComponentProps<typeof MoneyView>): JSX.Element {
  const it = money.useIt("your plan");
  return it.here === null ? it.wait : <it.here.MoneyView {...props} />;
}
