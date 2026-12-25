/** The draft board's styles (`ui/DraftBoard.tsx`).
 *
 * The teams share the width; with less than `--cell` for each, the board scrolls. On a cell
 * of 34% color the position's own letters are too faint to read, so they stand halfway to
 * the text's color. */
export const DRAFT_BOARD_CSS = `
.otp-grid-box { position: relative; max-height: 72dvh; overflow: auto; overscroll-behavior-x: contain; border-radius: var(--ot-radius-lg); background: var(--ot-surface); scrollbar-width: thin; scrollbar-color: var(--ot-line) transparent; }
.otp-board-grid { --cell: calc(112 * var(--ot-u, 1px)); table-layout: fixed; width: 100%; min-width: calc(36px + var(--teams) * (var(--cell) + 4px)); border-collapse: separate; border-spacing: 4px; font-size: var(--ot-text-sm); }
.otp-board-grid th { color: var(--ot-muted); font-weight: 600; font-size: var(--ot-text-xs); }
.otp-board-grid thead th { position: sticky; top: 0; z-index: 1; height: 32px; padding: 0 6px; box-sizing: border-box; background: var(--ot-surface); box-shadow: 0 0 0 4px var(--ot-surface); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otp-board-grid thead th[data-mine] { background: var(--ot-accent-bg); color: var(--ot-accent-text); font-weight: 700; }
.otp-board-grid tbody th, .otp-board-grid thead th:first-child { position: sticky; left: 0; z-index: 1; width: 28px; padding: 0; background: var(--ot-surface); font-variant-numeric: tabular-nums; }
.otp-board-grid thead th:first-child { z-index: 2; }
.otp-board-grid td { position: relative; height: 56px; padding: 4px 6px; box-sizing: border-box; border-radius: var(--ot-radius-sm); background: var(--ot-inset); line-height: 1.25; vertical-align: top; }
.otp-board-grid td[data-pos] { background: color-mix(in srgb, var(--pos) 34%, var(--ot-surface)); }
.otp-board-grid td[data-mine][data-pos] { box-shadow: 0 0 0 4px color-mix(in srgb, var(--ot-accent-mark) 45%, var(--ot-surface)); }
.otp-board-grid td[data-mine]:not([data-pos]) { background: color-mix(in srgb, var(--ot-accent-mark) 9%, var(--ot-inset)); }
.otp-board-grid td[data-now] { box-shadow: inset 0 0 0 2px var(--ot-accent-mark); }
.otp-cell-name { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 650; color: var(--ot-text); }
.otp-cell-line { display: flex; gap: 6px; font-size: var(--ot-text-xs); color: var(--ot-text-2); font-variant-numeric: tabular-nums; }
.otp-cell-line b { color: color-mix(in srgb, var(--pos) 50%, var(--ot-text)); }
.otp-face { position: absolute; right: 4px; bottom: 4px; width: 32px; height: 32px; border-radius: 50%; object-fit: cover; object-position: top; }
.otp-face[hidden] { display: none; }
.otp-cell-to { display: block; padding-right: 32px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--ot-text-xs); color: var(--ot-text-2); }
.otp-cell-now { color: var(--ot-accent-text); font-size: var(--ot-text-xs); font-weight: 700; }
.otp-grid-box:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
@media (forced-colors: active) { .otp-board-grid td[data-mine], .otp-board-grid td[data-now] { outline: 1px solid Highlight; } }
`;
