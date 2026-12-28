/** The season cards' own styles, over the shared site look: one card fills the screen,
 * with the dots and the buttons under it. */
export const SEASON_CSS = `
.otss-frame > :not(.ot-sitefoot) { width: 100%; max-width: 560px; margin-inline: auto; box-sizing: border-box; }
.otss-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); }
.otss-head h1 { margin: 0; font: 700 var(--ot-text-xl)/1.15 var(--ot-font-head); }
.otss-deck { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otss-stage { display: flex; min-height: calc(100svh - 340px); cursor: pointer; touch-action: pan-y; user-select: none; -webkit-user-select: none; }
.otss-card { display: flex; flex: 1; flex-direction: column; justify-content: center; gap: var(--ot-space-3); min-width: 0; padding: var(--ot-space-5) var(--ot-space-4); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-lg); background: var(--ot-surface); text-align: center; overflow-wrap: anywhere; }
.otss-title { margin: 0; color: var(--ot-accent-text); font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.otss-big { margin: 0; font: 700 var(--ot-text-hero)/1.05 var(--ot-font-head); font-variant-numeric: tabular-nums; text-wrap: balance; }
.otss-big[data-long] { font-size: var(--ot-text-display); }
.otss-lines { list-style: none; margin: 0; padding: 0; color: var(--ot-text-2); }
.otss-lines li { margin-top: var(--ot-space-2); text-wrap: balance; }
.otss-dots { display: flex; justify-content: center; gap: 6px; }
.otss-dots i { width: 8px; height: 8px; border-radius: 50%; background: var(--ot-line-strong); }
.otss-dots i[data-on] { background: var(--ot-accent-mark); }
.otss-controls { display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--ot-space-2); }
.otss-controls .ot-btn:disabled { opacity: 0.4; }
@media (max-width: 380px) { .otss-controls > .ots-cardshare-open { order: -1; flex-basis: 100%; } }
@media (orientation: landscape) and (max-height: 500px) { .otss-stage { min-height: 160px; } .otss-card { padding-block: var(--ot-space-3); gap: var(--ot-space-2); } }
`;
