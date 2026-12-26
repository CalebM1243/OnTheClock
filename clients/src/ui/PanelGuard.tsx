/**
 * The panel's own guard (#1345), in the panel's look: around each tab, so the clock, the
 * tabs and the picks go on when one breaks, and around the whole panel on a draft page,
 * so a fault there never reaches the draft room.
 */
import type { ComponentChildren, JSX } from "preact";

import { reportCrash } from "../core/reports";
import { Boundary } from "./Boundary";

export function PanelGuard(props: {
  readonly children?: ComponentChildren;
  readonly words: string;
  /** The button's words; "Try again" for one tab, "Restart the panel" for all of it. */
  readonly retry?: string;
  /** Offered beside it where the panel covers part of another site. */
  readonly onHide?: (() => void) | undefined;
  /** Around the whole panel, the block brings the panel's frame and colors with it. */
  readonly frame?: { readonly theme: "light" | "dark" | undefined };
}): JSX.Element {
  const { frame } = props;
  const framed = (block: JSX.Element): JSX.Element =>
    frame === undefined ? (
      block
    ) : (
      <section class="otc" data-theme={frame.theme} aria-label="Handcuff">
        {block}
      </section>
    );
  return (
    <Boundary
      onError={(error) => reportCrash(error)}
      fallback={(again) =>
        framed(
          <div class="otc-broken" role="alert">
            <p class="otc-broken-title">{props.words}</p>
            <p>If it happens again, tell us.</p>
            <button type="button" class="otc-btn" data-primary="true" onClick={again}>
              {props.retry ?? "Try again"}
            </button>
            {props.onHide === undefined ? null : (
              <button type="button" class="otc-btn" onClick={props.onHide}>
                Hide until the page is reloaded
              </button>
            )}
          </div>,
        )
      }
    >
      {props.children}
    </Boundary>
  );
}
