/** The cheat sheet's styles: a dark page to set it up, plain black on white to print. */
export const CHEATSHEET_CSS = `
#app { height: auto; display: block; }
.otl-form { display: grid; gap: 10px; grid-template-columns: 1fr auto; align-items: end; margin: 12px 0; }
@media (max-width: 640px) { .otl-form { grid-template-columns: 1fr; } }
.otl-form label { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: #cfd6df; }
.otl-form input, .otl-form select { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; }
.otl-form button, .cs-head button { min-height: 44px; padding: 0 16px; border-radius: 10px; border: 0; background: #ffb224; color: #1a1408; font: inherit; font-weight: 700; cursor: pointer; }
.otl-form :focus-visible, .cs-head button:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.cs-modes { display: inline-flex; flex-wrap: wrap; gap: 6px; padding: 4px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; margin-bottom: 12px; }
.cs-modes button { min-height: 40px; padding: 0 14px; border-radius: 9px; border: 0; background: transparent; color: #cfd6df; font: inherit; cursor: pointer; }
.cs-modes button.cs-on { background: #ffb224; color: #1a1408; font-weight: 700; }
.cs-modes button:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.ots-card .cs-hint { color: #a7b1bf; font-size: 14px; }
.cs-settings { display: grid; gap: 10px 14px; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); align-items: end; margin: 12px 0; }
.cs-settings label { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: #cfd6df; }
.cs-settings input, .cs-settings select { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; }
.cs-settings button { min-height: 44px; padding: 0 16px; border-radius: 10px; border: 0; background: #ffb224; color: #1a1408; font: inherit; font-weight: 700; cursor: pointer; }
.cs-settings :focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.cs-slots { grid-column: 1 / -1; display: grid; gap: 8px 12px; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); border: 1px solid #2a323d; border-radius: 12px; padding: 10px 12px 12px; margin: 0; }
.cs-slots legend { color: #cfd6df; font-size: 14px; padding: 0 6px; }
.cs-slots legend small { color: #a7b1bf; }
.cs-fill { grid-column: 1 / -1; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.cs-fill p { margin: 0; color: #cfd6df; font-size: 14px; flex-basis: 100%; }
.cs-settings .cs-fill button { background: transparent; color: #ffb224; border: 1px solid #5c4512; font-weight: 600; }
.cs-settings button:disabled { opacity: 0.5; cursor: not-allowed; }
.cs-head .cs-back { background: transparent; color: #7a5200; border: 1px solid #b07a10; }
.cs-sheet { background: #fff; color: #111; border-radius: 12px; padding: 16px 18px; font-size: 13px; line-height: 1.35; }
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
.cs-windows { display: table; width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 12px; }
.cs-windows caption { text-align: left; font-weight: 700; font-size: 13px; margin-bottom: 2px; }
.cs-windows th, .cs-windows td { color: #111; background: none; white-space: normal; font-weight: 400; border: 1px solid #888; padding: 2px 5px; text-align: left; vertical-align: top; }
.cs-windows th[scope=row] { white-space: nowrap; font-weight: 700; }
.cs-windows thead th { font-weight: 700; background: #eee; }
.cs-basis { color: #444; white-space: nowrap; }
.cs-foot { margin: 8px 0 0; font-size: 10.5px; color: #333; }
@page { size: letter portrait; margin: 0.4in; }
@media print {
  html, body { background: #fff !important; }
  body * { visibility: hidden; }
  .cs-sheet, .cs-sheet * { visibility: visible; }
  .cs-noprint { display: none !important; }
  .cs-modes { display: inline-flex; flex-wrap: wrap; gap: 6px; padding: 4px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; margin-bottom: 12px; }
.cs-modes button { min-height: 40px; padding: 0 14px; border-radius: 9px; border: 0; background: transparent; color: #cfd6df; font: inherit; cursor: pointer; }
.cs-modes button.cs-on { background: #ffb224; color: #1a1408; font-weight: 700; }
.cs-modes button:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.ots-card .cs-hint { color: #a7b1bf; font-size: 14px; }
.cs-settings { display: grid; gap: 10px 14px; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); align-items: end; margin: 12px 0; }
.cs-settings label { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: #cfd6df; }
.cs-settings input, .cs-settings select { min-height: 44px; padding: 0 12px; border-radius: 10px; border: 1px solid #2a323d; background: #0f1318; color: #eef1f5; font: inherit; }
.cs-settings button { min-height: 44px; padding: 0 16px; border-radius: 10px; border: 0; background: #ffb224; color: #1a1408; font: inherit; font-weight: 700; cursor: pointer; }
.cs-settings :focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.cs-slots { grid-column: 1 / -1; display: grid; gap: 8px 12px; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); border: 1px solid #2a323d; border-radius: 12px; padding: 10px 12px 12px; margin: 0; }
.cs-slots legend { color: #cfd6df; font-size: 14px; padding: 0 6px; }
.cs-slots legend small { color: #a7b1bf; }
.cs-fill { grid-column: 1 / -1; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.cs-fill p { margin: 0; color: #cfd6df; font-size: 14px; flex-basis: 100%; }
.cs-settings .cs-fill button { background: transparent; color: #ffb224; border: 1px solid #5c4512; font-weight: 600; }
.cs-settings button:disabled { opacity: 0.5; cursor: not-allowed; }
.cs-head .cs-back { background: transparent; color: #7a5200; border: 1px solid #b07a10; }
.cs-sheet { position: absolute; inset: 0 auto auto 0; width: 100%; padding: 0; border-radius: 0; font-size: 8.5pt; line-height: 1.2; }
  .cs-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 4px 10px; }
  .cs-windows { font-size: 8.5pt; page-break-inside: avoid; }
  .cs-tier b { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
`;
