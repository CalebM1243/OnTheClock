/** The draft night plan card, fetched when a draft is on the page. Nothing shows until then. */
import type { ComponentProps, JSX } from "preact";

import type { BoardFetch } from "./load";
import type { DraftState } from "../core/state";
import type { PanelView } from "../core/view";
import { browserStore } from "../site/browser-store";
import { part } from "../site/later";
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
  return (
    <PlanNowLater
      server={{ ...at, fetch: (at.fetch ?? window.fetch.bind(window)) as BoardFetch }}
      storage={browserStore()}
      snapshot={state.live.snapshot}
      slot={slot}
      teams={view.teams}
    />
  );
}
