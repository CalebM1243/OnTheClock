/** The club moves page's styles, over the shared site look. */
export const MOVES_CSS = `
.ot-mv-choices { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--ot-space-4); }
.ot-mv-choices label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.ot-mv-choices label.ot-mv-mine { flex-direction: row; align-items: center; min-height: 44px; }
.ot-mv-mine input { width: 24px; height: 24px; }
.ot-mv-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ot-mv-list li { min-width: 0; overflow-wrap: anywhere; padding: 8px 12px; border-radius: var(--ot-radius-md); background: linear-gradient(90deg, color-mix(in srgb, color-mix(in srgb, var(--team) 20%, var(--ot-inset)) var(--ot-team-wash), var(--ot-inset)), var(--ot-inset) 62%); }
.ot-mv-list p { margin: 4px 0 0; }
.ot-mv-numbers { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.ot-mv-mark { margin-left: 8px; padding: 0 6px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); font: 600 var(--ot-text-xs)/1.5 var(--ot-font); }
`;
