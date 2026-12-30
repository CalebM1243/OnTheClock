/** The third side of a trade, fetched when it is first asked for. */
import type { ComponentProps, JSX } from "preact";

import { part } from "../site/later";
import { Loading } from "./Loading";
import type { TradeThree } from "./TradeThree";

const code = part(
  "trade-three",
  () => import("./TradeThree"),
  () => "", // its styles are the trade page's
  <Loading>Opening a third side…</Loading>,
);

export function ThreeLater(props: ComponentProps<typeof TradeThree>): JSX.Element | null {
  const it = code.useIt("the third side");
  return it.here === null ? it.wait : <it.here.TradeThree {...props} />;
}
