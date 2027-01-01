import { PLAYER_SEARCH_CSS } from "../board/plan/search.styles";

/** "Compare ways to start" (WaysToStart.tsx). */
export const WAYS_CSS = `${PLAYER_SEARCH_CSS}
.otl-first-views { display: flex; align-self: stretch; }
.otl-first-views button { flex: 1 1 0; min-width: 0; min-height: 44px; padding: var(--ot-space-1) var(--ot-space-2); white-space: normal; }
.otl-first .otl-ways { display: block; }
.otl-first .otl-ways > li { display: block; border-top: 1px solid var(--ot-line); }
.otl-first .otl-ways > li:first-child { border-top: 0; }
:is(#app, .ots-frame) .otl-way-open { display: grid; gap: var(--ot-space-2); width: 100%; min-height: 44px; margin: 0; padding: var(--ot-space-3) 0; border: 0; border-radius: var(--ot-radius-md); background: none; box-shadow: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.otl-first .otl-way-head { display: flex; align-items: baseline; gap: var(--ot-space-2); }
.otl-way-head > strong { margin-inline-end: auto; }
.otl-way-head > span { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-way-head > .ots-icon { align-self: center; flex: none; color: var(--ot-muted); }
.otl-way-open[aria-expanded="true"] .ots-icon { transform: rotate(180deg); }
.otl-way > p { padding: var(--ot-space-2) 0; }
.otl-way-strip { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); max-width: 26rem; }
.otl-way-strip > span { display: flex; align-items: center; gap: var(--ot-space-1); }
@media (max-width: 479.98px) { .otl-way-strip > span { flex-direction: column; } }
.otl-way-open[aria-expanded="true"] .otl-way-strip { display: none; }
.otl-way-more { display: grid; gap: var(--ot-space-3); justify-items: start; padding-bottom: var(--ot-space-4); }
.otl-first .otl-way-more ul { grid-template-columns: repeat(auto-fit, minmax(min(100%, 18rem), 1fr)); width: 100%; }
.otl-first .otl-way-more li { flex-direction: row; gap: var(--ot-space-3); min-height: 44px; }
.otl-way-who { display: grid; min-width: 0; overflow-wrap: anywhere; }
.otl-way-who > .otl-first-times { font-size: var(--ot-text-sm); }
.otl-way-after { display: grid; gap: var(--ot-space-2); justify-items: start; }
.otl-first .otl-way-after h3 { margin: 0; font-size: var(--ot-text-md); }
.otl-way-said:empty { display: none; }
.otl-first > .otbp-search { max-width: 26rem; }
`;
