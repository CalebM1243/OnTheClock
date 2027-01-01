/** The chosen tab's panel. In a guillotine league (ESPN, or the Sleeper one picked on the
 * Waivers tab) a page about head-to-head games gives way to Who's left, and Trades says
 * what there is instead (issue #1465). */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { DRAFT_GATED, DraftGate } from "./DraftGate";
import { useGuillotine } from "./kind";
import { meta } from "./more-meta";
import { MorePage } from "./more-loader";
import type { LeagueTab, TabProps } from "./types";

export function OpponentsGate(
  props: TabProps & {
    readonly tab?: LeagueTab | undefined;
    /** Opens a tab in place of this one, so Back doesn't come back to it. */
    readonly onReplaceTab?: ((id: string) => void) | undefined;
  },
): JSX.Element {
  const { tab, onReplaceTab, ...shared } = props;
  const check = tab?.needsOpponents === true;
  const gated = useGuillotine(shared, check) === true && check;
  // Trades keeps its place in the row of tabs; the others are gone from the menu.
  const hidden = gated && tab.id !== "trade";
  useEffect(() => {
    if (hidden) onReplaceTab?.(meta("who").id);
  }, [hidden]);
  // Who's left reads the season's two answers, which a finished league no longer has: then
  // the page says the season is over instead (issue #1599).
  if (hidden || tab?.id === meta("who").id) {
    return (
      <DraftGate {...shared} tab={meta("who").id}>
        {() => <MorePage {...shared} page="who" />}
      </DraftGate>
    );
  }
  if (gated) {
    return (
      <section class="ots-card">
        <p data-page-heading>We don&apos;t suggest trades in guillotine leagues yet.</p>
        {shared.onOpenTab && (
          <button type="button" class="ot-btn" onClick={() => shared.onOpenTab?.(meta("moves").id)}>
            {meta("moves").label}
          </button>
        )}
      </section>
    );
  }
  if (tab !== undefined && DRAFT_GATED.has(tab.id)) {
    return (
      <DraftGate {...shared} tab={tab.id}>
        {() => tab.panel(shared)}
      </DraftGate>
    );
  }
  return <>{tab?.panel(shared)}</>;
}
