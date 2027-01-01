/** The stats page's styles, over the stats page's frame and cards. */
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";

export const PLAYER_STATS_CSS = `
#app { height: auto; display: block; }
.otps-row { display: flex; flex-wrap: wrap; align-items: end; gap: var(--ot-space-2) var(--ot-space-3); }
.otps-pick { display: flex; flex-direction: column; gap: 2px; min-width: 0; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
:is(#app, .ots-frame) .otps-pick select { min-width: 0; }
.otps-least input { width: 8em; }
.otps-more { display: none; }
@media (max-width: 600px) {
  .otps-more { display: inline-flex; align-items: center; gap: var(--ot-space-1); }
  .otps-more[aria-expanded="true"] svg { transform: rotate(180deg); }
  .otps-choices[data-open="false"] > :is(.otps-scoring, .otps-more ~ .ot-chips) { display: none; }
}
@media (max-width: 480px) {
  .otps-find, .otps-least { flex: 1 1 8em; }
  .otps-find input, .otps-least input { width: 100%; }
}
.otps-last[aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); }
.otps-note { margin: 0; color: var(--ot-text-2); }
.otps { padding-inline: var(--ot-space-3); }
.otps-scroll { overflow-x: auto; overscroll-behavior-x: contain; }
/* The stats frame makes tables blocks; this one fills its card. */
.ots-frame .otps-table { display: table; margin: 0; overflow: visible; width: 100%; border-collapse: separate; border-spacing: 0; }
.otps-table th, .otps-table td { padding: var(--ot-space-1) var(--ot-space-1); border-bottom: 1px solid var(--ot-line); text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; vertical-align: middle; }
.otps-table thead th, .otps-table thead td { font-size: var(--ot-text-xs); font-weight: 600; color: var(--ot-muted); text-transform: none; letter-spacing: 0; }
.otps-groups th { text-align: center; }
.ots-frame .otps-table thead button { display: block; box-shadow: none; min-height: 44px; min-width: 32px; width: 100%; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: inherit; cursor: pointer; }
.otps-table thead [aria-sort] { color: var(--ot-text); }
.otps-table thead [aria-sort] button::after { content: " ↓"; }
.otps-table thead [aria-sort="ascending"] button::after { content: " ↑"; }
/* The face and name stay while the numbers slide under them. */
.otps-table tbody th, .otps-table thead tr > :first-child { position: sticky; left: 0; z-index: 2; background: var(--ot-surface); text-align: left; font-weight: 400; }
.otps-table tbody th { white-space: normal; }
.otps-who { display: flex; align-items: center; gap: var(--ot-space-2); width: clamp(10em, 34vw, 15em); }
.otps-words { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otps-name { font-weight: 650; }
.otps-table td[data-few] { color: var(--ot-muted); }
.otps-table tr[data-at="true"] > * { border-block: 2px solid var(--ot-accent-mark); }
.otps > .ot-btn { margin-top: var(--ot-space-3); }
.otps-save { align-self: flex-start; }
@media (max-width: 420px) { .otps-who .op-pic { --d: 28px; } .otps-who { width: 10em; } }
@media (forced-colors: active) { .otps-last[aria-pressed="true"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
${PLAYER_PIC_CSS}
`;
