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

const LOOK_MS = 80;
/** The longest a jump is followed. */
const FOLLOW_MS = 3000;
const BY_HAND = ["touchstart", "wheel", "keydown", "mousedown"] as const;
let leaveJump: (() => void) | undefined;

const inSight = (top: number): boolean => top >= 0 && top < window.innerHeight / 2;

/** Sees a gliding jump to its end. Safari can drop the glide when the page grows under it, as
 * it does while the rest of the list comes in, and then nothing moves. So once the heading has
 * stood still out of sight, the page goes there at once, unless the person scrolled or tapped
 * meanwhile. */
function follow(head: HTMLElement): void {
  leaveJump?.();
  let last: number | undefined;
  let still = 0;
  const timer = setInterval(() => {
    const { top } = head.getBoundingClientRect();
    still = top === last ? still + 1 : 0;
    last = top;
    if (still < 2) return;
    leave();
    if (!inSight(top)) head.scrollIntoView({ behavior: "instant", block: "start" });
  }, LOOK_MS);
  const end = setTimeout(() => leave(), FOLLOW_MS);
  const leave = (): void => {
    clearInterval(timer);
    clearTimeout(end);
    for (const kind of BY_HAND) window.removeEventListener(kind, leave);
    leaveJump = undefined;
  };
  for (const kind of BY_HAND) window.addEventListener(kind, leave, { passive: true });
  leaveJump = leave;
}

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
  if (!calm) follow(head);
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
