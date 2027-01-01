/**
 * What a public page offers next: a quiet link to the front page, because a page that is
 * there to be read has no next action.
 */
import type { JSX } from "preact";

export function NextStep(): JSX.Element {
  return (
    <p class="ot-next">
      <a class="ot-next-how" href="../">
        See what Handcuff does
      </a>
    </p>
  );
}

export const NEXT_STEP_CSS = `
.ot-next { margin: 0; }
.ot-next a { display: inline-flex; align-items: center; min-height: 44px; text-decoration: none; }
.ot-next-how { color: var(--ot-muted); font-size: var(--ot-text-sm); }
/* The same mark as the quiet folds ("About these numbers"), before the words. */
.ot-next .ot-next-how::before { content: ""; box-sizing: border-box; width: 7px; height: 7px; margin: 0 10px 2px 3px; border-right: 2px solid currentColor; border-bottom: 2px solid currentColor; transform: rotate(-45deg); }
`;
