/** The row of a spot to fix (fix-row.tsx), on This week and Lineup. */
export const FIX_CSS = `
.otl-bare-row { padding-bottom: var(--ot-space-3); margin-bottom: var(--ot-space-3); border-bottom: 1px solid var(--ot-line); }
.otl-fix { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-1); width: 100%; min-width: 0; container-type: inline-size; }
.otl-fix[data-asks] { min-height: 92px; }
.otl-fix-pair { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); align-items: center; gap: var(--ot-space-2); width: 100%; }
.otl-fix-side { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.otl-fix-words { display: flex; flex-direction: column; align-items: flex-start; min-width: 0; overflow-wrap: anywhere; }
.otl-fix-words strong { line-height: 1.25; }
.otl-fix-words > span:not(.op-meta) { color: var(--ot-muted); }
.otl-fix-side .otl-fix-words > span:not(.op-meta) { font-size: var(--ot-text-sm); }
.otl-fix-tail { display: flex; flex-wrap: wrap; align-items: center; column-gap: var(--ot-space-3); width: 100%; }
.ots-frame .otl-fix-tail .otl-note, .ots-card .otl-fix-tail .otl-note { margin: 0; font-size: var(--ot-text-base); }
.otl-fix-arrow { display: flex; color: var(--ot-muted); }
.ots-frame .otl-fix-more { position: relative; z-index: 2; min-height: var(--ot-control); margin-block: -10px -8px; padding: 0; border: 0; background: none; box-shadow: none; color: var(--ot-link); font: inherit; font-weight: 600; text-decoration: underline; cursor: pointer; }
@container (max-width: 22em) { .otl-fix-pair { grid-template-columns: minmax(0, 1fr); } .otl-fix-arrow { margin-left: var(--ot-space-3); transform: rotate(90deg); width: max-content; } }
`;
