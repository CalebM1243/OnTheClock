/** The pick clock's strip and the other teams' picks as they come. Loaded with the draft. */
import { NARROW, WIDE } from "./sideways.styles";

const UNSEEN =
  "position: absolute; width: 1px; height: 1px; min-height: 0; margin: -1px; padding: 0; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0;";

const HEIGHT = "calc(100dvh - 24px - var(--strip) - 12px)";

export const CLOCK_CSS = `
.otp-draft:has(> .otp-clock) { --strip: 76px; }
.otp-clock { --soft: var(--ot-text-2); --text: var(--ot-text); --raised: var(--ot-raised); --strong-line: var(--ot-line-strong); --accent: var(--ot-accent); --otc-u: var(--ot-u, 1px);
  grid-column: 1 / -1; grid-row: 1; position: sticky; top: 12px; z-index: 4; display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); min-height: var(--strip); padding: 8px var(--ot-space-4); box-sizing: border-box; border-radius: var(--ot-radius-lg); background: var(--ot-surface); color: var(--ot-text); box-shadow: var(--ot-card-shadow); }
.otp-clock[data-mine="true"] { background: linear-gradient(100deg, var(--ot-accent-bg), var(--ot-surface) 75%); box-shadow: var(--ot-lead-shadow); }
.otp-clock[data-low="true"] { background: var(--ot-bad-bg); }
.otp-clock[data-held="true"] { background: var(--ot-surface); }
.otp-count { flex: none; min-width: 3.1ch; font-family: var(--ot-font-head); font-size: var(--ot-text-display); font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1; color: var(--ot-accent-text); }
.otp-clock[data-low="true"] .otp-count { color: var(--ot-bad); }
.otp-clock[data-held="true"] .otp-count { color: var(--ot-muted); }
.otp-clock-words { flex: 1 1 7em; min-width: 0; display: grid; line-height: 1.25; }
.otp-clock-words strong { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; overflow-wrap: anywhere; }
.otp-clock-words span { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otp-clock-buttons { flex: none; display: flex; flex-wrap: wrap; justify-content: flex-end; gap: var(--ot-space-2); }
.otp-clock-buttons button { min-width: 88px; }
.otp-goon { height: 44px; padding: 0 var(--ot-space-4); border: 0; border-radius: var(--ot-radius-md); background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otp-goon:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-clock-bar { position: absolute; left: var(--ot-space-4); right: var(--ot-space-4); bottom: 4px; height: 4px; border-radius: var(--ot-radius-pill); background: var(--ot-accent); transform-origin: left; transition: transform 250ms linear; }
.otp-clock[data-low="true"] .otp-clock-bar { background: var(--ot-bad); }
.otp-clock[data-held="true"] .otp-clock-bar { background: var(--ot-line-strong); }
.otp-clock .otc-tell-menu { color: var(--ot-text); }
@media (prefers-reduced-motion: reduce) { .otp-clock-bar { display: none; } .otp-roll li { animation: none !important; } }
@media (forced-colors: active) { .otp-clock-bar { background: Highlight; } .otp-goon { border: 1px solid ButtonBorder; } }
/* The strip says whose turn it is, so the page's own line is for a screen reader only. */
.otp-draft.otp-draft:has(> .otp-clock) #otp-turn { ${UNSEEN} }
.otp-draft:has(> .otp-clock) .otp-advice .otc-clock:not([data-behind="true"]) { ${UNSEEN} }

/* While the other teams pick, their picks stand where the advice will be: the same place and
   size, so nothing moves when the person's turn comes. */
.otp-roll { grid-column: 2; display: flex; flex-direction: column; gap: var(--ot-space-2); box-sizing: border-box; padding: var(--ot-space-4); overflow: hidden; border-radius: var(--ot-radius-lg); background: var(--ot-surface); box-shadow: var(--ot-card-shadow); }
.otp-roll-next { flex: none; display: flex; align-items: baseline; gap: var(--ot-space-3); margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; }
.otp-roll-next b { color: var(--ot-muted); }
.otp-roll-took { flex: none; margin: 0; padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-bad-bg); color: var(--ot-text); font-weight: 600; }
.otp-roll ol { flex: 1 1 auto; min-height: 0; list-style: none; margin: 0 calc(-1 * var(--ot-space-2)); padding: 0; overflow-y: auto; scrollbar-width: thin; scrollbar-color: var(--ot-line) transparent; }
.otp-roll li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; padding: 6px var(--ot-space-2); box-sizing: border-box; border-top: 1px solid var(--ot-line); }
.otp-roll li:first-child { border-top: 0; animation: otp-came 280ms ease-out; }
.otp-roll li > b { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otp-roll .otp-me { background: var(--ot-accent-bg); border-radius: var(--ot-radius-sm); }
@keyframes otp-came { from { opacity: 0; transform: translateY(-10px); } }

.otp-draft:has(> .otp-clock) > :is(.otp-board, .otp-advice, .otp-covered, .otp-roll) { grid-row: 2; }
@media ${WIDE} {
  .otp-draft:has(> .otp-clock) > :is(.otp-advice, .otp-roll) { position: sticky; top: calc(24px + var(--strip)); height: ${HEIGHT}; }
  .otp-draft:has(> .otp-clock) > .otp-board { height: ${HEIGHT}; }
}
@media ${NARROW} {
  .otp-draft:has(> .otp-clock) > :is(.otp-board, .otp-advice, .otp-covered, .otp-roll) { grid-row: auto; }
  .otp-clock { top: 0; margin: 0; border-radius: 0; padding-inline: 12px; gap: var(--ot-space-2); }
  .otp-clock:not([data-mine="true"]) .otc-tell { display: none; }
  .otp-clock-bar { left: 0; right: 0; bottom: 0; border-radius: 0; }
  .otp-clock-words strong { font-size: var(--ot-text-md); }
  .otp-clock-buttons button { min-width: 0; padding-inline: 12px; }
  .otp-roll { grid-column: 1; margin: 0; border-radius: 0; }
  .otp-draft.otp-draft:has(> .otp-clock):has(#otp-heading) > :is(.otp-advice, .otp-roll) { height: calc(100dvh - 60px - var(--strip) - env(safe-area-inset-top) - env(safe-area-inset-bottom)); min-height: 440px; }
}`;
