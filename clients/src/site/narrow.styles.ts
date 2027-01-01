/**
 * Three rules for a small phone (#2266), shared by the pages that list players in rows.
 *
 * - Name first: `.ot-keep` (or every name under `.ot-keeps`) stays on one line, and what gives
 *   way beside it is `.ot-cut`, the team that has him. Both end in dots when they can't fit;
 *   the whole text stays in the page for a screen reader.
 * - Table to the right: `.ot-wide` has a soft edge while there is more that way (site/MoreRight.tsx).
 * - With large text nothing is cut: everything wraps again. The limit is in em, so it follows
 *   the text size a person asks their phone for (320 px at twice the size is 10 em).
 */
export const NARROW_CSS = `
.ot-keep, .ot-keeps .op-name, .ot-cut { display: block; min-width: 0; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ot-wide { position: relative; min-width: 0; }
.ot-wide[data-more="true"]::after { content: ""; position: absolute; top: 1px; bottom: 1px; right: 1px; width: 28px; z-index: 4; pointer-events: none; background: linear-gradient(to right, transparent, color-mix(in srgb, var(--ot-text) 24%, transparent)); }
@media (max-width: 17em) { .ot-keep, .ot-keeps .op-name, .ot-cut { white-space: normal; overflow: visible; overflow-wrap: anywhere; } }
@media print { .ot-keep, .ot-keeps .op-name, .ot-cut { white-space: normal; overflow: visible; } .ot-wide::after { display: none; } }
`;
