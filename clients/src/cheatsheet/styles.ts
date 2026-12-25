/** The cheat sheet's styles: the shared dark look to set it up, plain black on white to
 * print. The sheet itself keeps fixed print colours (paper, not screen). */
export const CHEATSHEET_CSS = `
.otl-form { display: grid; gap: var(--ot-space-3); grid-template-columns: 1fr auto; align-items: end; margin: var(--ot-space-3) 0; }
@media (max-width: 640px) { .otl-form { grid-template-columns: 1fr; } }
.cs-head button { min-height: var(--ot-control); padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; cursor: pointer; }
.cs-modes { margin-bottom: var(--ot-space-3); }
.cs-head .cs-spot-unknown { flex: 1 0 100%; font-weight: 600; }
.cs-modes button { white-space: normal; min-width: 0; padding: var(--ot-space-1) var(--ot-space-3); }
.ots-card .cs-hint { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.cs-settings { display: grid; gap: var(--ot-space-3) var(--ot-space-4); grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); align-items: end; margin: var(--ot-space-3) 0; }
.cs-settings label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.cs-settings button { min-height: var(--ot-control); padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-accent-mark); background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; }
.cs-settings button:disabled { background: var(--ot-raised); border-color: var(--ot-line); color: var(--ot-muted); }
.cs-slots { grid-column: 1 / -1; display: grid; gap: var(--ot-space-2) var(--ot-space-3); grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); padding: var(--ot-space-3); margin: 0; }
.cs-slots legend { color: var(--ot-text-2); font-size: var(--ot-text-sm); padding: 0 6px; }
.cs-slots legend small { color: var(--ot-muted); }
.cs-head .cs-back { background: transparent; color: #7a5200; border: 1px solid #b07a10; }
.cs-sheet { background: #fff; color: #111; border-radius: var(--ot-radius-md); padding: var(--ot-space-4) 18px; font-size: 13px; line-height: 1.35; }
.cs-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 16px; border-bottom: 2px solid #111; padding-bottom: 6px; margin-bottom: 8px; }
.cs-head h2 { margin: 0; font-size: 18px; }
.cs-head p { margin: 0; flex: 1; }
.cs-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 14px; }
@media (max-width: 720px) { .cs-grid { grid-template-columns: 1fr; } }
.cs-pos { break-inside: avoid; }
.cs-pos h3 { margin: 0 0 2px; font-size: 13px; border-bottom: 1px solid #111; }
.cs-tier { margin: 2px 0; display: flex; flex-wrap: wrap; gap: 0 8px; align-items: baseline; }
.cs-tier b { display: inline-block; min-width: 1.4em; color: #fff; background: #111; text-align: center; border-radius: 3px; font-size: 11px; }
.cs-player small { color: #444; }
.cs-price { font-weight: 700; color: #111 !important; }
.ots-frame .cs-windows { display: table; width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 12px; }
.cs-windows caption { text-align: left; font-weight: 700; font-size: 13px; margin-bottom: 2px; }
.ots-frame .cs-windows th, .ots-frame .cs-windows td { color: #111; background: none; white-space: normal; font-weight: 400; font-size: 12px; text-transform: none; letter-spacing: 0; border: 1px solid #888; padding: 2px 5px; text-align: left; vertical-align: top; }
.ots-frame .cs-windows th[scope=row] { white-space: nowrap; font-weight: 700; }
.ots-frame .cs-windows thead th { font-weight: 700; background: #eee; }
.cs-basis { color: #444; white-space: nowrap; }
.cs-mark { font-weight: 700; margin-right: 2px; }
.cs-mark-avoid { text-decoration: none; }
.cs-marks { margin: 0 0 6px; }
.cs-marks p { margin: 2px 0; font-size: 11px; }
.cs-hurt { font-weight: 700; }
.cs-foot { margin: 8px 0 0; font-size: 10.5px; color: #333; }
@page { size: letter portrait; margin: 0.4in; }
@media print {
  html, body { background: #fff !important; }
  body * { visibility: hidden; }
  .cs-sheet, .cs-sheet * { visibility: visible; }
  .cs-noprint { display: none !important; }
  .cs-sheet { position: absolute; inset: 0 auto auto 0; width: 100%; padding: 0; border-radius: 0; font-size: 8.5pt; line-height: 1.2; }
  .cs-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 4px 10px; }
  .ots-frame .cs-windows { font-size: 8.5pt; page-break-inside: avoid; }
  .cs-tier b { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
`;
