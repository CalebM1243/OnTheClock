/** The keeper page's styles, over the shared site look and the League page's forms. */
export const KEEPERS_CSS = `
.otk-fold > summary { min-height: 44px; display: flex; align-items: center; cursor: pointer; font-weight: 600; }
.otk-fold[open] > summary { margin-bottom: var(--ot-space-2); }
.otk-fold > p { margin: 0; }
.otk-grid { display: grid; gap: var(--ot-space-3); grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); }
.otk-grid + .ot-btn { margin-top: var(--ot-space-3); }
.otk-grid label, .otk-search label, .otk-list label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.otk-grid label { justify-content: flex-end; }
.otk-hint { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 400; letter-spacing: 0; text-transform: none; }
.otk-list { list-style: none; margin: 0 0 var(--ot-space-4); padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otk-list li { display: grid; grid-template-columns: 1fr auto auto; gap: var(--ot-space-2) var(--ot-space-3); align-items: end; padding: var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-inset); border: 1px solid var(--ot-line); }
.otk-list label { width: 110px; font-size: var(--ot-text-xs); }
.otk-name { font-size: var(--ot-text-base); align-self: center; }
.otk-name small, .otk-found small, .otk-table small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
@media (max-width: 640px) { .otk-list li { grid-template-columns: 1fr auto; } .otk-name { grid-column: 1 / -1; } }
.otk-search { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otk-found { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otk-found button { width: 100%; min-height: var(--ot-control); padding: 0 var(--ot-space-4); text-align: left; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-line); background: var(--ot-inset); color: var(--ot-text); }
.otk-found button:hover { border-color: var(--ot-accent-line); background: var(--ot-raised); }
.otk-verdict { font-size: var(--ot-text-md); margin: var(--ot-space-4) 0 var(--ot-space-2); }
.otk-keep { color: var(--ot-good); }
.otk-caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-sm); padding-bottom: 6px; }
.otk-table th[scope="row"] { font-weight: 600; }
.otk-table th.num, .otk-table td.num { text-align: right; }
`;
