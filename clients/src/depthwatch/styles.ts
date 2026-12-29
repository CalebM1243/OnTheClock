/** Depth chart watch's styles, over the shared site look. */
export const DEPTH_CSS = `
.ot-dw-choices { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--ot-space-4); }
.ot-dw-choices label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.ot-dw-choices label.ot-dw-mine { flex-direction: row; align-items: center; min-height: 44px; }
.ot-dw-mine input { width: 24px; height: 24px; }
.ot-dw-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ot-dw-list li { min-width: 0; overflow-wrap: anywhere; padding: 8px 12px; border-radius: var(--ot-radius-md); background: linear-gradient(90deg, color-mix(in srgb, color-mix(in srgb, var(--team) 20%, var(--ot-inset)) var(--ot-team-wash), var(--ot-inset)), var(--ot-inset) 62%); }
.ot-dw-move { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); margin: 4px 0 0; }
.ot-dw-way { font-weight: 600; }
.ot-dw-way[data-way="up"] { color: var(--ot-good); }
.ot-dw-way[data-way="down"] { color: var(--ot-bad); }
`;
