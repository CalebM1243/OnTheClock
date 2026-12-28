/** The colored draft board: it scrolls both ways inside its card, the head row and the
 * round column staying put. Loss is mixed far heavier than gain, so the two differ in
 * lightness as well as in hue, and every cell carries its number. */
export const RESULT_BOARD_CSS = `
.otrb { min-width: 0; }
.otrb-play { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-3); margin-bottom: var(--ot-space-3); }
.otrb-play button { min-width: 6.5rem; min-height: 44px; }
.otrb-play input { flex: 1; min-width: 8rem; max-width: 420px; height: 44px; accent-color: var(--ot-accent-mark); }
.otrb-count { color: var(--ot-muted); font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otrb-box { overflow: auto; max-height: 70vh; overscroll-behavior: contain; }
.otrb .otrb-grid { display: table; --cell: calc(92 * var(--ot-u, 1px)); table-layout: fixed; width: 100%; min-width: calc(32px + var(--teams) * (var(--cell) + 4px)); border-collapse: separate; border-spacing: 4px; font-size: var(--ot-text-xs); }
.otrb-grid thead th { position: sticky; top: 0; z-index: 2; background: var(--ot-surface); box-shadow: 0 0 0 4px var(--ot-surface); padding: 0; }
.otrb-grid thead th button { width: 100%; min-height: 44px; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 2px 4px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-sm); background: var(--ot-btn); color: var(--ot-text); font: inherit; cursor: pointer; }
.otrb-grid thead th button[aria-pressed="true"] { border-color: var(--ot-accent-mark); background: var(--ot-accent-bg); color: var(--ot-accent-text); }
.otrb-team { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otrb-grid tbody th, .otrb-grid thead th:first-child { position: sticky; left: 0; z-index: 1; width: 24px; background: var(--ot-surface); color: var(--ot-muted); font-variant-numeric: tabular-nums; }
.otrb-grid thead th:first-child { z-index: 3; }
.otrb-grid td { position: relative; height: 84px; padding: 4px; box-sizing: border-box; border-radius: var(--ot-radius-sm); background: var(--ot-inset); vertical-align: top; }
.otrb-grid td[data-step="0"] { background: color-mix(in srgb, var(--ot-loss) 40%, var(--ot-surface)); }
.otrb-grid td[data-step="1"] { background: color-mix(in srgb, var(--ot-loss) 22%, var(--ot-surface)); }
.otrb-grid td[data-step="3"] { background: color-mix(in srgb, var(--ot-gain) 12%, var(--ot-surface)); }
.otrb-grid td[data-step="4"] { background: color-mix(in srgb, var(--ot-gain) 24%, var(--ot-surface)); }
.otrb-grid td[data-out] { box-shadow: inset 0 0 0 3px var(--ot-text); }
.otrb-grid td[data-dim] { opacity: 0.3; }
.otrb-pick { display: flex; flex-direction: column; align-items: center; gap: 1px; min-width: 0; color: var(--ot-text); line-height: 1.2; }
.otrb-name { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 650; }
.otrb-line { display: flex; gap: 4px; font-variant-numeric: tabular-nums; }
.otrb-owner { position: absolute; top: 2px; right: 2px; }
.otrb-owner .ots-team { --d: 18px; }
`;
