/** The claim list's sheet (ClaimsSheet.tsx), over the hand-off sheet's. */
export const CLAIMS_CSS = `
.otl-claims, .otl-claim-steps { display: flex; flex-direction: column; gap: var(--ot-space-2); margin: 0; padding: 0; list-style: none; }
.otl-claim { display: flex; flex-direction: column; gap: var(--ot-space-1); padding: var(--ot-space-2); border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.otl-claim[data-dragged] { outline: 2px dashed var(--ot-link); }
.otl-claim-top { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.otl-claim-top .op-cell { flex: 1 1 0; min-width: 0; }
.otl-claim-handle { display: grid; place-items: center; min-width: 32px; min-height: 44px; color: var(--ot-muted); cursor: grab; touch-action: none; user-select: none; }
.otl-claim-at { font-variant-numeric: tabular-nums; font-weight: 700; }
.otl-claim-moves { display: inline-flex; }
.ots-frame .otl-claim-moves button { min-width: 44px; min-height: 44px; display: inline-grid; place-items: center; padding: 0; border: 0; background: transparent; color: var(--ot-text); font: inherit; cursor: pointer; }
.ots-frame .otl-claim-moves button:disabled { opacity: 0.35; cursor: default; }
.otl-claim-choices { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); }
.otl-claim-choices label { display: inline-flex; align-items: center; gap: var(--ot-space-1); }
.otl-claim-choices input { width: 5em; min-height: 44px; }
.otl-claim-choices select { flex: 1 1 130px; min-width: 0; min-height: 44px; }
.otl-claim-fault { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-claim[data-result] .otl-claim-choices { opacity: 0.6; }
.otl-claim-could { font-weight: 600; }
.otl-claim-steps label { display: flex; gap: var(--ot-space-2); align-items: flex-start; min-height: 44px; }
.otl-claim-steps input { width: 24px; height: 24px; flex: none; }
`;
