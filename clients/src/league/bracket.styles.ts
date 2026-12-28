/** The drawn playoff bracket (Bracket.tsx), added to the Playoff odds tab's styles. */
export const BRACKET_CSS = `
.otl-br { margin-top: var(--ot-space-5); }
.otl-br-champion { display: flex; align-items: center; gap: var(--ot-space-3); margin: 0 0 var(--ot-space-4); }
.otl-br-champion > span:last-child { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; font-size: var(--ot-text-lg); }
.otl-br-small { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.ots-frame .otl-br-pick { flex-wrap: wrap; margin-bottom: var(--ot-space-3); }
.otl-br-rounds, .otl-br-games { list-style: none; margin: 0; padding: 0; min-width: 0; }
.otl-br-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 var(--ot-space-2); margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-sm); }
.otl-br-games { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otl-br-slot { display: flex; flex-direction: column; justify-content: center; min-width: 0; position: relative; }
.otl-br-game { border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-surface); min-width: 0; }
.otl-br-game[data-mine] { border-color: var(--ot-accent-mark); box-shadow: 0 0 0 1px var(--ot-accent-mark); }
.otl-br-you { display: block; padding: var(--ot-space-1) var(--ot-space-3) 0; color: var(--ot-accent-mark); font-size: var(--ot-text-xs); font-weight: 700; }
.otl-br-side { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; padding: var(--ot-space-1) var(--ot-space-3); box-sizing: border-box; min-width: 0; }
.otl-br-side + .otl-br-side { border-top: 1px solid var(--ot-line); }
.otl-br-seed { flex: none; min-width: 1.5ch; text-align: right; color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otl-br-name { flex: 1; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.otl-br-figs { flex: none; display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 0 var(--ot-space-2); font-variant-numeric: tabular-nums; }
.otl-br-chance { color: var(--ot-text-2); font-weight: 600; }
.otl-br-side[data-won="true"] { font-weight: 700; }
.otl-br-side[data-won="false"] { color: var(--ot-muted); }
.otl-br-unknown, .otl-br-bye { color: var(--ot-muted); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
/* A computer: a column a round, each game level with the middle of the two that feed it. */
.otl-br-rounds[data-wide] { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); grid-template-rows: auto 1fr; column-gap: var(--ot-space-6); }
.otl-br-rounds[data-wide] > .otl-br-round { display: grid; grid-row: span 2; grid-template-rows: subgrid; }
.otl-br-rounds[data-wide] .otl-br-games { gap: 0; }
.otl-br-rounds[data-wide] .otl-br-slot { flex: 1 1 0; padding: var(--ot-space-2) 0; }
.otl-br-rounds[data-wide] .otl-br-games[data-joined] > .otl-br-slot::before { content: ""; position: absolute; right: 100%; top: 50%; width: calc(var(--ot-space-6) / 2); border-top: 1px solid var(--ot-muted); }
.otl-br-rounds[data-wide] > .otl-br-round:has(+ .otl-br-round > [data-joined]) .otl-br-slot::after { content: ""; position: absolute; left: 100%; width: calc(var(--ot-space-6) / 2); height: 50%; box-sizing: border-box; border-right: 1px solid var(--ot-muted); }
.otl-br-rounds[data-wide] > .otl-br-round:has(+ .otl-br-round > [data-joined]) .otl-br-slot:nth-child(odd)::after { top: 50%; border-top: 1px solid var(--ot-muted); }
.otl-br-rounds[data-wide] > .otl-br-round:has(+ .otl-br-round > [data-joined]) .otl-br-slot:nth-child(even)::after { bottom: 50%; border-bottom: 1px solid var(--ot-muted); }
@media (forced-colors: active) { .otl-br-game[data-mine] { border: 3px solid Highlight; } }
`;
