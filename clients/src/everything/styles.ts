import { TWO_FROM } from "../site/wide";

/** Everything's own styles, over the shared site look and the stats page's. */
export const ALL_CSS = `
@media not all and ${TWO_FROM} { .ots-frame > :not(.ots-header, .ot-sitefoot) { max-width: 760px; } }
.ota-search { display: block; }
.ota-search input { width: 100%; box-sizing: border-box; }
.ota-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.ota-list { list-style: none; margin: 0; padding: 0; }
.ota-list li { border-top: 1px solid var(--ot-line); }
.ota-row { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 56px; padding: var(--ot-space-2) 0; box-sizing: border-box; color: var(--ot-text); text-decoration: none; }
.ota-row:hover .ota-name { text-decoration: underline; }
.ota-row svg { flex: none; color: var(--ot-muted); }
.ota-mark { flex: none; display: inline-flex; }
.ota-words { display: flex; flex: 1; flex-direction: column; gap: 2px; min-width: 0; }
.ota-name { display: flex; align-items: center; gap: 6px; font-weight: 500; }
.ota-line, .ota-note { color: var(--ot-text-2); }
.ota-new { font-size: var(--ot-text-sm); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-sm); padding: 0 6px; }
.ota-list li.ota-editing { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); }
.ota-editing > .ota-row { flex: 1 1 14em; min-width: 0; }
.ota-pin { min-height: 44px; }
.ota-edit { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-4); }
.ota-edit p { margin: 0; }
.ota-edit p:empty { display: none; }
.ota-group summary h2 { display: inline; margin: 0; }
/* With no note between them, the first row would sit against the heading. */
.ota-group summary + .ota-list { margin-top: var(--ot-space-2); }
`;
