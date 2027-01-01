/** "Share this trade" beside a checked trade's answer (issue #2046). Only this button is
 * in the page; the sheet and the card come when it is tapped. */
import type { JSX } from "preact";

import type { TradeAnalysisOut } from "../core/api.gen";
import { ShareButton } from "./ShareButton";

export function ShareTrade(props: {
  readonly analysis: TradeAnalysisOut;
  /** The person's team, when it is in the trade. */
  readonly you: string | null;
}): JSX.Element {
  return (
    <ShareButton
      label="Share this trade"
      load={() => import("./sheets").then((m) => m.TradeSheet)}
      sheet={{ analysis: props.analysis, you: props.you }}
    />
  );
}
