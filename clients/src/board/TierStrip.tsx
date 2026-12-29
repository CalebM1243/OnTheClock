/**
 * The strip above the tiers: one bar per player, as high as his value, tier by tier, so the
 * places where value drops can be seen at a glance. Each tier is a button that goes to it.
 */
import type { JSX } from "preact";

import type { Tier } from "./model";

/** How far the strip goes: later tiers are nearly flat, and a phone has no room for them. */
const MAX_TIERS = 10;
const MAX_PLAYERS = 90;

/** The tiers the strip shows: the first ones, never the injured (tier 0). */
export function stripTiers(tiers: readonly Tier[]): Tier[] {
  const shown: Tier[] = [];
  let players = 0;
  for (const tier of tiers) {
    if (tier.number === 0 || shown.length === MAX_TIERS) break;
    players += tier.players.length;
    if (shown.length > 0 && players > MAX_PLAYERS) break;
    shown.push(tier);
  }
  return shown;
}

export const tierHeadId = (number: number): string => `otb-tier-head-${number}`;

function goTo(number: number): void {
  const head = document.getElementById(tierHeadId(number));
  if (head === null) return;
  const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  // A phone draws a tier only as it nears the screen, at a guessed height until then
  // (styles.ts). Safari keeps the place it aimed at from the guesses and lands short, so every
  // tier is drawn before the jump.
  head.closest(".otb-tier")?.parentElement?.setAttribute("data-jumped", "");
  head.focus({ preventScroll: true });
  head.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
}

export function TierStrip(props: { readonly tiers: readonly Tier[] }): JSX.Element | null {
  const tiers = stripTiers(props.tiers);
  if (tiers.length < 2) return null;
  const top = Math.max(1, ...tiers.flatMap((t) => t.players.map((p) => p.value)));
  return (
    <div class="otb-strip" role="group" aria-label="Go to a tier">
      {tiers.map((tier) => (
        <button
          key={tier.number}
          type="button"
          class={`otb-strip-tier otb-tier-${Math.min(tier.number, 8)}`}
          style={{ flexGrow: tier.players.length }}
          aria-label={`Tier ${tier.number}, ${tier.players.length} player${tier.players.length === 1 ? "" : "s"}`}
          onClick={() => goTo(tier.number)}
        >
          <span class="otb-strip-bars" aria-hidden="true">
            {tier.players.map((p) => (
              <i
                key={p.playerId}
                style={{ height: `${Math.max(3, Math.min(100, (p.value / top) * 100))}%` }}
              />
            ))}
          </span>
          <span class="otb-strip-n" aria-hidden="true">
            {tier.number}
          </span>
        </button>
      ))}
    </div>
  );
}
