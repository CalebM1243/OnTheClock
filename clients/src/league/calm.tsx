/** The calm row for a page with nothing to do (This week, Waivers): a small tick and the
 * words, as one low card. */
import type { JSX } from "preact";

/** The small drawing over a page with nothing to do. */
export function CalmMark(): JSX.Element {
  return (
    <span class="otl-calm-mark" aria-hidden="true">
      <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor">
        <path
          d="M5 12.5l4.5 4.5L19 7.5"
          stroke-width="2.4"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </svg>
    </span>
  );
}

export const CALM_CSS = `
/* Nothing to do: one row, with what else there is right under it. */
.otl-week.otl-flat { display: flex; flex-direction: column; justify-content: center; min-height: 48px; padding-block: var(--ot-space-2); }
.otl-flat .otl-calm { flex-direction: row; justify-content: flex-start; padding: 0; text-align: left; }
.otl-flat .otl-calm-mark { width: 32px; height: 32px; }
.otl-flat .otl-calm-mark svg { width: 18px; height: 18px; }
.otl-calm { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-5) var(--ot-space-4); text-align: center; }
.otl-calm h2, .otl-calm p { margin: 0; max-width: 46ch; }
.otl-calm-mark { display: flex; flex: none; align-items: center; justify-content: center; width: 56px; height: 56px; border-radius: 50%; background: var(--ot-good-bg); color: var(--ot-good); }
`;
