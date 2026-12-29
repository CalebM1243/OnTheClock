/** "Season preview": one row a team (disc, name, chance, bar, projected wins), opened to
 * the team's lineup. */
export const PREVIEW_CSS = `
.otpv-teams { margin: var(--ot-space-3) 0; padding: 0; list-style: none; }
.otpv-teams > li { border-top: 1px solid var(--ot-line); }
.otpv-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: var(--ot-space-1) var(--ot-space-2); align-items: center; width: 100%; min-height: 56px; padding: var(--ot-space-2) 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.otpv-teams [data-mine] .otpv-name { color: var(--ot-accent-text); }
.otpv-name { font-weight: 700; overflow-wrap: anywhere; }
.otpv-chance { font-variant-numeric: tabular-nums; font-weight: 700; }
.otpv-bar { grid-column: 2 / -1; height: 8px; border-radius: var(--ot-radius-sm); background: var(--ot-inset); overflow: hidden; }
.otpv-bar > span { display: block; height: 100%; background: var(--ot-accent-mark); }
.otpv-wins { grid-column: 2 / -1; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otpv-detail { padding: 0 0 var(--ot-space-3); }
.otpv-detail p { margin: 0 0 var(--ot-space-2); }
.otpv-lineup { margin: 0; padding: 0; list-style: none; }
.otpv-lineup li { display: grid; grid-template-columns: 4.5rem 36px minmax(0, 1fr) auto; gap: var(--ot-space-2); align-items: center; min-height: 44px; }
.otpv-slot, .otpv-rank { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otpv-player { overflow-wrap: anywhere; }
@media (min-width: 900px) {
  .otpv-row { grid-template-columns: auto minmax(0, 14rem) minmax(0, 1fr) 5rem 15rem; }
  .otpv-bar { grid-column: 3; grid-row: 1; }
  .otpv-chance { grid-column: 4; grid-row: 1; text-align: right; }
  .otpv-wins { grid-column: 5; grid-row: 1; }
  .otpv-lineup { max-width: 36rem; }
}
`;
