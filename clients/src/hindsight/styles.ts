/** The best possible draft page's own styles, over the shared site and rewind looks. */
export const HINDSIGHT_CSS = `
.otbd-summary, .ots-frame > .ots-card { grid-template-columns: minmax(0, 1fr); }
.otbd-summary h2 { margin: 0; font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); text-wrap: balance; }
.otbd-summary p { margin: var(--ot-space-2) 0 0; }
.otbd-share { margin-top: var(--ot-space-3); justify-self: start; }
.otbd-back { align-self: flex-start; background: none; border: 0; padding: 0; min-height: var(--ot-control); color: var(--ot-accent-text); font: inherit; font-weight: 700; cursor: pointer; }
.otbd-picks { list-style: none; margin: 0; padding: 0; }
.otbd-picks li { border-top: 1px solid var(--ot-line); padding: var(--ot-space-3) 0; }
.otbd-picks li:first-child { border-top: 0; }
.otbd-when { margin: 0 0 var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otbd-player { display: grid; grid-template-columns: minmax(0, 1fr) max-content; column-gap: var(--ot-space-3); align-items: center; padding: var(--ot-space-1) 0; }
.otbd-who { grid-column: 1 / -1; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otbd-pts { font-variant-numeric: tabular-nums; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
`;
