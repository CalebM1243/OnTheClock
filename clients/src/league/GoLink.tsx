/** The one button to the league's page on ESPN or Sleeper, where every change is made: it
 * stands under the last thing to do on a tab, and on a phone stays in view once the first is read. The page never makes a change itself; this
 * only saves finding the league and the team. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { Platform } from "./load";
import { platformLink, siteName } from "./platform-link";

export interface Go {
  readonly platform: Platform;
  readonly leagueId: string;
}

/** The first row of the list the button stands under. */
const FIRST = ".otl-jobs:not(.otl-alert-list) > li, .otl-swaps > li";

/** The movements a row is carried by, its own or those of what it stands in. */
const movesOf = (row: Element): Animation[] =>
  (document.getAnimations?.() ?? []).filter((one) => {
    const { target } = one.effect as KeyframeEffect;
    return target?.contains(row) === true;
  });

/** Whether the button may stay in view over the rows (the phone styles in styles.ts): only
 * while the first row ends above it, so the page says what to do before where to do it, and
 * never when large text would make it cover more than a quarter of the screen. */
function useSticking(go: { readonly current: HTMLDivElement | null }): boolean {
  const [sticking, setSticking] = useState(false);
  // On every render, since the first row is another one once its job is done.
  useEffect(() => {
    const button = go.current;
    const first = button?.parentElement?.querySelector(FIRST);
    if (!button || !first || typeof IntersectionObserver === "undefined") return;
    // The room under it for the bottom bar, "auto" where the button never stays in view.
    const under = Number.parseFloat(getComputedStyle(button).bottom);
    const height = button.offsetHeight;
    let live = true;
    if (Number.isNaN(under) || height > innerHeight / 4) {
      setSticking(false);
      return;
    }
    const seen = new IntersectionObserver(
      (entries) => {
        const whole = entries.at(-1)?.intersectionRatio === 1;
        const moving = whole ? [] : movesOf(first);
        if (moving.length === 0) setSticking(whole);
        else {
          // Still on its way up (ui/motion.ts): look again where it comes to stand.
          void Promise.allSettled(moving.map((one) => one.finished)).then(() => {
            if (!live) return;
            seen.unobserve(first);
            seen.observe(first);
          });
        }
      },
      // Endless upwards, so a row that has scrolled past still counts as seen.
      { rootMargin: `99999px 0px -${Math.ceil(under + height)}px 0px`, threshold: 1 },
    );
    seen.observe(first);
    return () => {
      live = false;
      seen.disconnect();
    };
  });
  return sticking;
}

export function GoLink(props: {
  readonly go: Go | undefined;
  /** How many changes are listed above it, said from two up. */
  readonly changes?: number;
  /** Some of them are the pickups, in the card beside this one. */
  readonly others?: boolean;
  /** No amber: something else on the page is the next step, or the change is a poor one. */
  readonly plain?: boolean;
  readonly onGo?: () => void;
  /** There are moves to list: the button shows them first, and they lead to the league. */
  readonly onSet?: (() => void) | undefined;
}): JSX.Element | null {
  const box = useRef<HTMLDivElement>(null);
  const sticking = useSticking(box);
  if (props.go === undefined) return null;
  const href = platformLink(props.go.platform, props.go.leagueId);
  if (href === null) return null;
  const { changes = 0 } = props;
  return (
    <div ref={box} class="otl-go" data-sticking={sticking}>
      {changes > 1 && (
        <p class="otl-go-count">
          {changes} changes to make{props.others === true && ", pickups included"}
        </p>
      )}
      {props.onSet !== undefined ? (
        <button
          type="button"
          class="ot-btn"
          data-kind={props.plain === true ? undefined : "primary"}
          aria-haspopup="dialog"
          onClick={props.onSet}
        >
          Set it on {siteName(props.go.platform)}
        </button>
      ) : (
        <a
          class="ot-btn"
          data-kind={props.plain === true ? undefined : "primary"}
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          onClick={props.onGo}
        >
          Open {siteName(props.go.platform)}
        </a>
      )}
    </div>
  );
}
