/** The rookies page's own styles, over the frame and cards. */
export const ROOKIES_CSS = `
.otr-seg { margin: 0 var(--ot-space-3) var(--ot-space-3) 0; flex-wrap: wrap; }
.otr-seg button { flex: 0 1 auto; min-width: 44px; padding-inline: var(--ot-space-3); }
.otr-list { list-style: none; margin: 0 0 var(--ot-space-3); padding-block: 0; }
.otr-row { display: flex; align-items: flex-start; gap: var(--ot-space-3); position: relative; padding: var(--ot-space-3) 0; border-bottom: 1px solid var(--ot-line); }
.otr-row:last-child { border-bottom: 0; }
.otr-main { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.otr-main p { margin: 0 0 var(--ot-space-1); }
.otr-main small, .otr-extra, .otr-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otr-row .otc-star { position: relative; z-index: 1; min-width: 44px; min-height: 44px; color: var(--ot-muted); }
.otr-row .otc-star[aria-pressed="true"] { color: var(--ot-accent-mark); }
.otr-board { display: inline-flex; align-items: center; min-height: 44px; }
.otr-later { font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
`;
