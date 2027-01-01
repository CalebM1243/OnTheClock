/** The grade page's own styles, over the shared site look. */
export const GRADE_CSS = `
.ots-frame > :not(.ots-header, .ot-sitefoot) { max-width: 680px; }
.ots-frame > .otgr-ask, .ots-frame > .otgr-results { grid-template-columns: minmax(0, 1fr); }
.otgr-form { display: flex; flex-direction: column; gap: var(--ot-space-3); margin: 0; padding: 0; max-width: none; }
.otgr-form label { font-weight: 600; }
:is(#app, .ots-frame) .otgr-form input { width: 100%; max-width: 100%; min-height: var(--ot-control); box-sizing: border-box; }
.otgr-ask p { margin: var(--ot-space-3) 0 0; }
.otgr-said { color: var(--ot-muted); }
.otgr-said:empty { display: none; }
.otgr-problem { color: var(--ot-bad); }
.otgr-problem a { display: inline-flex; align-items: center; min-height: var(--ot-control); }
.otgr-results h2 { margin: 0; }
.otgr-results h2:focus { outline: none; }
.otgr-teams, .otgr-players { list-style: none; margin: 0; padding: 0; }
.otgr-team { border-top: 1px solid var(--ot-line); }
.otgr-team summary { display: grid; grid-template-columns: max-content 1.5em minmax(0, 1fr) max-content; gap: var(--ot-space-2); align-items: center; min-height: var(--ot-control); cursor: pointer; padding: var(--ot-space-2) 0; }
.otgr-place { color: var(--ot-muted); font-variant-numeric: tabular-nums; text-align: right; }
.otgr-name { overflow-wrap: anywhere; font-weight: 600; }
.otgr-grade { font-size: var(--ot-text-lg); min-width: 2em; text-align: right; }
.otgr-players li { display: grid; grid-template-columns: 4.5em minmax(0, 1fr) max-content; gap: var(--ot-space-3); padding: var(--ot-space-1) 0; font-size: var(--ot-text-sm); }
.otgr-pick, .otgr-meta { color: var(--ot-muted); font-variant-numeric: tabular-nums; }
.otgr-player { overflow-wrap: anywhere; }
.otgr-team .otgr-share { margin: var(--ot-space-2) 0 var(--ot-space-3); }
.otgr-basis { margin: 0; color: var(--ot-text-2); }
.otgr-how summary { cursor: pointer; min-height: var(--ot-control); display: flex; align-items: center; }
.otgr-how p { margin: 0 0 var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otgr-results > p > a { display: inline-flex; align-items: center; justify-content: center; min-height: var(--ot-control); }
`;
