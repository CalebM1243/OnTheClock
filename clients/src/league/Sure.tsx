/**
 * How sure the advice is, in full (HowSure.tsx): one sentence for the lineup, one for the
 * pickups. It stands in a tab's "About these numbers" fold.
 */
import type { JSX } from "preact";

import type { LineupOut } from "../core/api.gen";
import { howSureText, type Sureness } from "./HowSure";
import type { Platform } from "./load";

export function Sure(props: {
  /** The lineup the sentence is about, or null for none (also a knocked-out team). */
  readonly lineup: LineupOut | null;
  /** Whether the pickups use the late bid rule, or null when there are no pickups to speak of. */
  readonly lateBid: boolean | null;
  readonly platform: Platform | undefined;
  /** Name what each sentence is about ("How sure about your lineup:"): for two on one page. */
  readonly about?: boolean;
  /** Say how sure the lineup is even with nobody to seat (the Lineup tab, knocked out). */
  readonly always?: boolean;
}): JSX.Element | null {
  const { lineup, lateBid } = props;
  const parts: { readonly name: string; readonly what: Sureness }[] = [];
  if (lineup !== null && (lineup.best.length > 0 || props.always === true)) {
    parts.push({
      name: "lineup",
      what: {
        tab: "lineup",
        platform: props.platform,
        guillotine: Boolean(lineup.survive),
        weeklySource: lineup.weeklySource,
      },
    });
  }
  if (lateBid !== null) parts.push({ name: "pickups", what: { tab: "waivers", lateBid } });
  if (parts.length === 0) return null;
  const named = props.about !== false && parts.length > 1;
  return (
    <>
      {parts.map((p) => (
        <p key={p.name} class="otl-sure">
          {named
            ? howSureText(p.what).replace("How sure:", `How sure about your ${p.name}:`)
            : howSureText(p.what)}
        </p>
      ))}
    </>
  );
}
