/**
 * One fold for how sure the advice is: closed, its line says it ("Lineup: tested. Pickups:
 * not proven."); open, the full sentences of the Lineup and Waivers tabs (HowSure.tsx).
 */
import type { JSX } from "preact";

import type { LineupOut } from "../core/api.gen";
import { howSureShort, howSureText, type Sureness } from "./HowSure";
import type { Platform } from "./load";

export function Sure(props: {
  /** The lineup the sentence is about, or null for none (also a knocked-out team). */
  readonly lineup: LineupOut | null;
  /** Whether the pickups use the late bid rule, or null when there are no pickups to speak of. */
  readonly lateBid: boolean | null;
  readonly platform: Platform | undefined;
  /** Name what each sentence is about ("How sure about your lineup:"): for two on one page. */
  readonly about?: boolean;
  /** The fold is a card of its own, and shows for a knocked-out team too (the Lineup tab). */
  readonly card?: boolean;
}): JSX.Element | null {
  const { lineup, lateBid } = props;
  const parts: { readonly name: string; readonly what: Sureness }[] = [];
  if (lineup !== null && (lineup.best.length > 0 || props.card === true)) {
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
  const closed = parts
    .map((p) => `${p.name.charAt(0).toUpperCase()}${p.name.slice(1)}: ${howSureShort(p.what)}.`)
    .join(" ");
  const named = props.about !== false && parts.length > 1;
  return (
    <details class={props.card === true ? "ots-card otl-sure-fold" : "otl-sure-fold"}>
      <summary>
        <span>
          <strong>How sure are we?</strong> {closed}
        </span>
      </summary>
      {parts.map((p) => (
        <p key={p.name} class="otl-sure">
          {named
            ? howSureText(p.what).replace("How sure:", `How sure about your ${p.name}:`)
            : howSureText(p.what)}
        </p>
      ))}
    </details>
  );
}
