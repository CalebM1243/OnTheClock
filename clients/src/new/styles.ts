import { TWO_FROM } from "../site/wide";

/** The What's new page's own styles, over the shared site look and the stats page's. From
 * a computer's width the list is two columns across the page (`.ots-list2`); under it, one
 * column held to a readable line. */
export const NEW_CSS = `
@media not all and ${TWO_FROM} { .ots-frame > :not(.ots-header, .ot-sitefoot) { max-width: 760px; } }
.otn-list { list-style: none; margin: 0; padding: 0; }
.otn-list li { border-top: 1px solid var(--ot-line); }
.otn-list li:first-child { border-top: 0; }
.otn-row { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; padding: var(--ot-space-1) 0; box-sizing: border-box; color: var(--ot-text); text-decoration: none; }
.otn-list.otn-list.otn-list > li:not(.otn-best) { padding-block: 0; }
.otn-row:hover .otn-title { text-decoration: underline; }
.otn-words { display: flex; flex: 1; flex-direction: column; gap: 2px; min-width: 0; }
.otn-title { display: flex; flex: 1; align-items: center; gap: 6px; font-weight: 500; }
.otn-text { color: var(--ot-text-2); }
.otn-words > * { margin: 0; }
.otn-group { margin: var(--ot-space-3) 0 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otn-best { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-3) 0; }
/* With very large text "Open" goes under the words, which else get a few letters a line. */
.otn-best > .otn-words { flex: 1 1 9em; }
.otn-best > svg { flex: none; color: var(--ot-text-2); }
.otn-open { display: inline-flex; align-items: center; min-height: 44px; padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); color: var(--ot-text); font-weight: 600; text-decoration: none; }
.otn-open:hover { background: var(--ot-raised); }
.otn-smaller { margin-top: var(--ot-space-3); border-top: 1px solid var(--ot-line); }
.otn-earlier summary, .otn-smaller summary { min-height: 44px; display: flex; align-items: center; cursor: pointer; font-weight: 600; }
.otn-row svg { flex: none; color: var(--ot-muted); }
`;
