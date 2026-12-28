import { CHARTKIT_CSS } from "./chartkit.styles";

export const BARS_CSS = `${CHARTKIT_CSS}
.otc-bars { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otc-row { display: grid; grid-template-columns: 28px minmax(6em, 30%) minmax(0, 1fr) var(--otc-reserve, 4em); align-items: center; gap: 10px; min-height: 40px; padding: 4px 0; box-sizing: border-box; }
.otc-name { color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 600; line-height: 1.25; overflow-wrap: anywhere; }
.otc-track { grid-area: 1 / 3; display: grid; align-items: center; min-height: 26px; }
.otc-half { display: flex; align-items: center; min-width: 0; min-height: inherit; }
.otc-left { justify-content: flex-end; border-right: 1px solid var(--ot-axis); }
.otc-right { justify-content: flex-start; }
.otc-bar { height: 16px; min-width: 2px; flex: none; }
.otc-pos { background: var(--ot-gain); border-radius: 0 4px 4px 0; }
.otc-neg { background: var(--ot-loss); border-radius: 4px 0 0 4px; }
.otc-val { grid-area: 1 / 4; text-align: right; color: var(--ot-text); font-family: var(--ot-font-head); font-size: var(--ot-text-md); font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
/* A phone: the bar under the name, so it has the row's whole width. */
@media (max-width: 480px) {
  .otc-row { grid-template-columns: 28px minmax(0, 1fr) auto; gap: 2px var(--ot-space-2); min-height: 52px; }
  .otc-row > :is([data-team], .ots-team) { grid-row: 1 / 3; }
  .otc-val { grid-area: 1 / 3; }
  .otc-track { grid-area: 2 / 2 / 3 / 4; min-height: 16px; }
  .otc-bar { height: 12px; }
}
@media (forced-colors: active) { .otc-bar { forced-color-adjust: none; background: CanvasText; } }
`;
