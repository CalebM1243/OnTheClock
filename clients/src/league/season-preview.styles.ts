/** "Season preview": one row a team (disc, name, chance, bar, projected wins), opened to
 * the team's lineup. */
export const SEASON_PREVIEW_CSS = `
.otsp-teams { margin: var(--ot-space-3) 0; padding: 0; list-style: none; }
.otsp-teams > li { border-top: 1px solid var(--ot-line); }
.otsp-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: var(--ot-space-1) var(--ot-space-2); align-items: center; width: 100%; min-height: 56px; padding: var(--ot-space-2) 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.otsp-teams [data-mine] .otsp-name { color: var(--ot-accent-text); }
.otsp-name { font-weight: 700; overflow-wrap: anywhere; }
.otsp-chance { font-variant-numeric: tabular-nums; font-weight: 700; }
.otsp-bar { grid-column: 2 / -1; height: 8px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); overflow: hidden; }
.otsp-bar > span { display: block; height: 100%; background: var(--ot-accent-mark); }
.otsp-wins { grid-column: 2 / -1; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otsp-detail { padding: 0 0 var(--ot-space-3); }
.otsp-detail p { margin: 0 0 var(--ot-space-2); }
.otsp-lineup { margin: 0; padding: 0; list-style: none; }
.otsp-lineup li { display: grid; grid-template-columns: 4.5rem 36px minmax(0, 1fr) auto; gap: var(--ot-space-2); align-items: center; min-height: 44px; }
.otsp-slot, .otsp-rank { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otsp-player { overflow-wrap: anywhere; }
@media (min-width: 900px) {
  .otsp-row { grid-template-columns: auto minmax(0, 14rem) minmax(0, 1fr) 5rem 15rem; }
  .otsp-bar { grid-column: 3; grid-row: 1; }
  .otsp-chance { grid-column: 4; grid-row: 1; text-align: right; }
  .otsp-wins { grid-column: 5; grid-row: 1; }
  .otsp-lineup { max-width: 36rem; }
}
`;
