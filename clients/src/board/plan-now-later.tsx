/** The draft night plan card, fetched when a draft is on the page. Nothing shows until then. */
import type { ComponentProps, JSX } from "preact";

import type { BoardFetch } from "./load";
import type { DraftState } from "../core/state";
import type { PanelView } from "../core/view";
import { browserStore } from "../site/browser-store";
import { part } from "../site/later";
import type { PlanBids } from "./plan/PlanBids";
import type { PlanNow } from "./plan/PlanNow";

const code = part(
  "plan-now",
  () => import("./plan/PlanNow"),
  (it) => it.PLAN_NOW_CSS,
);

export function PlanNowLater(props: ComponentProps<typeof PlanNow>): JSX.Element | null {
  const it = code.useIt("your plan");
  return it.here === null ? null : <it.here.PlanNow {...props} />;
}

/** An auction's card (#3002), which only an auction loads. */
const bids = part(
  "plan-bids",
  () => import("./plan/PlanBids"),
  (it) => it.PLAN_BIDS_CSS,
);

function PlanBidsLater(props: ComponentProps<typeof PlanBids>): JSX.Element | null {
  const it = bids.useIt("your plan");
  return it.here === null ? null : <it.here.PlanBids {...props} />;
}

/** The card for the draft on the panel; nothing before the first board arrives. */
export function planCard(
  at: {
    readonly serverUrl: string;
    readonly token: string;
    readonly fetch?: unknown;
  },
  state: DraftState,
  view: PanelView,
  slot: number | null,
): JSX.Element | null {
  if (!state.live) return null;
  const { snapshot } = state.live;
  const props = {
    server: { ...at, fetch: (at.fetch ?? window.fetch.bind(window)) as BoardFetch },
    storage: browserStore(),
    snapshot,
    slot,
  };
  if (snapshot.context.settings.draftType === "auction")
    return <PlanBidsLater {...props} up={view.advice?.auction?.onBlock?.playerId ?? null} />;
  return <PlanNowLater {...props} teams={view.teams} />;
}
