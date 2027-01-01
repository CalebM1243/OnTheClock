/** The Monday mock page (MondayApp.tsx). */
export const MONDAY_CSS = `
.omo-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-3); margin: var(--ot-space-3) 0 0; }
.omo-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.omo-form { display: flex; flex-wrap: wrap; gap: var(--ot-space-3) var(--ot-space-5); margin: var(--ot-space-3) 0 0; }
.omo-choose { display: flex; flex-direction: column; gap: var(--ot-space-1); max-width: 24rem; font-size: var(--ot-text-sm); }
.omo-weeks { margin: 0 0 var(--ot-space-3); }
.omo-top { display: grid; gap: var(--ot-space-4); align-items: start; }
.omo-top > *, .omo-side > * { margin: 0; min-width: 0; }
.omo-side { display: grid; gap: var(--ot-space-4); }
.omo-lead { margin: var(--ot-space-1) 0 0; font-size: var(--ot-text-lg); font-weight: 600; }
.omo-team, .omo-moved { list-style: none; margin: var(--ot-space-3) 0 0; padding: 0; }
:is(.omo-team, .omo-moved) li { position: relative; display: flex; align-items: center; gap: var(--ot-space-3); min-height: 56px; padding: var(--ot-space-1) 0; }
:is(.omo-team, .omo-moved) li + li { border-top: 1px solid var(--ot-line); }
.omo-at { flex: none; width: 3em; color: var(--ot-muted); font-variant-numeric: tabular-nums; }
.omo-who { display: flex; flex: 1; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.omo-who strong { font-weight: 600; }
.omo-who small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.omo-who .omo-news { color: var(--ot-text-2); }
.omo-was s { text-decoration-thickness: 2px; }
.omo-team li[data-changed] .omo-at { color: var(--ot-accent-text); font-weight: 700; }
.omo-way { flex: none; padding: 2px var(--ot-space-2); border-radius: var(--ot-radius-sm); background: var(--ot-inset); font-size: var(--ot-text-sm); font-weight: 600; }
.omo-way[data-way="up"] { background: var(--ot-accent-bg); color: var(--ot-accent-text); }
.omo-facts p { margin: var(--ot-space-2) 0 0; }
.omo-board .otp-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.omo-board { margin-top: var(--ot-space-4); }
.omo-board th button { all: unset; box-sizing: border-box; display: block; width: 100%; overflow: hidden; text-overflow: ellipsis; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; line-height: 32px; }
.omo-board th button:focus-visible { outline: 2px solid var(--ot-link); outline-offset: -2px; }
.omo-line { display: block; width: 100%; height: 96px; margin: var(--ot-space-3) 0 0; }
.omo-line polyline { fill: none; stroke: var(--ot-accent-mark); stroke-width: 3; stroke-linejoin: round; stroke-linecap: round; vector-effect: non-scaling-stroke; }
.omo-each { list-style: none; margin: var(--ot-space-3) 0 0; padding: 0; }
.omo-each li { display: grid; grid-template-columns: 5em 6em minmax(0, 1fr); gap: var(--ot-space-3); padding: var(--ot-space-2) 0; }
.omo-each li + li { border-top: 1px solid var(--ot-line); }
.omo-each strong { font-variant-numeric: tabular-nums; }
@media (min-width: 900px) { .omo-top { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } .omo-other .omo-team { columns: 2; column-gap: var(--ot-space-5); } .omo-other li { break-inside: avoid; } }
`;
