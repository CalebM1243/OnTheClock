/** The best seasons page (SeasonsApp.tsx). */
export const SEASONS_CSS = `
.otse-controls { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otse-year { display: flex; align-items: center; gap: var(--ot-space-3); max-width: 420px; }
.otse-year label { display: flex; flex: 1; flex-direction: column; align-items: center; min-width: 0; }
.otse-year input { width: 100%; min-height: 44px; accent-color: var(--ot-accent-mark); }
.otse-year button { min-width: 44px; min-height: 44px; }
.otse-scoring { display: flex; align-items: center; gap: var(--ot-space-3); }
.otse-question { align-self: flex-start; }
/* Five positions on one row of a phone. */
.otse-controls .ot-seg button { min-width: 48px; min-height: 44px; }
/* On a laptop the choices run across the card, so the list starts near the top. */
@media (min-width: 900px) {
  .otse-controls { flex-direction: row; flex-wrap: wrap; align-items: center; column-gap: var(--ot-space-4); }
  .otse-year { flex: 1 1 260px; }
  .otse-question { align-self: center; }
}
.otse-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otse-note a { display: inline-flex; align-items: center; min-width: 44px; min-height: 44px; }
.otse-list { list-style: none; margin: 0; padding: 0; }
.otse-list li { display: flex; align-items: center; gap: var(--ot-space-3); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.otse-rank { min-width: 2ch; text-align: right; font-variant-numeric: tabular-nums; color: var(--ot-muted); }
.otse-disc { flex: none; display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; background: var(--ot-inset); border: 1px solid var(--ot-line); font-size: var(--ot-text-sm); font-weight: 600; }
.otse-who { display: flex; flex: 1; flex-direction: column; align-items: flex-start; min-width: 0; overflow-wrap: anywhere; }
.otse-who button { max-width: 100%; justify-content: flex-start; white-space: normal; overflow-wrap: anywhere; min-width: 44px; min-height: 44px; padding: 0; border: 0; background: none; color: var(--ot-text); font: inherit; font-weight: 700; text-align: left; text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
.otse-points { display: flex; flex-direction: column; align-items: flex-end; font-variant-numeric: tabular-nums; }
`;
