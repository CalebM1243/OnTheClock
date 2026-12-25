/**
 * What a public page offers next: a quiet link to the front page, because a page that is
 * there to be read has no next action.
 */
import type { JSX } from "preact";

export function NextStep(): JSX.Element {
  return (
    <p class="ot-next">
      <a class="ot-next-how" href="../">
        › See what Handcuff does
      </a>
    </p>
  );
}

export const NEXT_STEP_CSS = `
.ot-next { margin: 0; }
.ot-next a { display: inline-flex; align-items: center; min-height: 44px; text-decoration: none; }
.ot-next-how { color: var(--ot-muted); font-size: var(--ot-text-sm); }
`;
