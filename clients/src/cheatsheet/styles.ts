/** The cheat sheet's styles: the shared dark look to set it up, plain black on white to
 * print. The sheet itself keeps fixed print colours (paper, not screen). */
export const CHEATSHEET_CSS = `
.otl-form { display: grid; gap: var(--ot-space-3); grid-template-columns: 1fr auto; align-items: end; margin: var(--ot-space-3) 0; }
@media (max-width: 640px) { .otl-form { grid-template-columns: 1fr; } }
.cs-head button { min-height: var(--ot-control); padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; cursor: pointer; }
.cs-spot-line { flex: 1 0 100%; display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; font-weight: 600; }
/* On the white sheet in dark mode too, so the sheet's own ink, not the page's label color. */
.cs-spot-line label { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; color: inherit; }
.cs-spot-line select { min-height: var(--ot-control); max-width: 100%; }
.cs-modes { margin-bottom: var(--ot-space-3); } @media (max-width: 520px) { .cs-modes { display: grid; } }
.cs-modes button { white-space: normal; min-width: 0; padding: var(--ot-space-1) var(--ot-space-3); }
/* A league chosen: what is used, the draft spot, the button; the rest folded. */
.cs-used, .cs-spot, .cs-make, .cs-fold { grid-column: 1 / -1; }
.cs-settings .cs-spot { max-width: 420px; font-size: var(--ot-text-sm); }
.cs-used { margin: 0; color: var(--ot-text-2); }
.cs-fold > summary { min-height: 44px; display: flex; align-items: center; gap: 8px; cursor: pointer; font-weight: 600; }
.cs-fold .cs-modes { grid-column: 1 / -1; }
.cs-settings { display: grid; gap: var(--ot-space-3) var(--ot-space-4); grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); align-items: end; margin: var(--ot-space-3) 0; }
.cs-settings label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.cs-settings .cs-make { min-height: var(--ot-control); padding: 0 var(--ot-space-4); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-accent-edge); background: var(--ot-accent); color: var(--ot-accent-ink); font-weight: 700; }
.cs-settings .cs-make:disabled { background: var(--ot-raised); border-color: var(--ot-line); color: var(--ot-muted); }
.cs-slots { grid-column: 1 / -1; display: grid; gap: var(--ot-space-2); grid-template-columns: repeat(auto-fill, minmax(min(100%, max(140 * var(--ot-u), min(162px, 50% - 4px))), 1fr)); border: 0; padding: 0; margin: 0; }
.ots-frame .cs-slots label { flex-direction: row; align-items: center; justify-content: space-between; gap: 6px; min-height: 52px; padding: 4px 4px 4px 12px; border-radius: 12px; background: linear-gradient(var(--pos), var(--pos)) 0 50% / 4px 26px no-repeat, var(--ot-inset); color: var(--ot-text); font-size: var(--ot-text-sm); font-weight: 650; line-height: 1.15; }
.ots-frame .cs-slots label[data-none] { color: var(--ot-muted); font-weight: 500; }
.ots-frame .cs-slots input { flex: 0 1 52px; width: 52px; min-width: 36px; padding: 0 4px; text-align: center; font-weight: 700; }
.cs-settings .cs-make { min-width: 220px; } @media (min-width: 641px) { .cs-settings .cs-make { justify-self: start; } }
.cs-setup { display: grid; gap: var(--ot-space-4); } .cs-setup > * { min-width: 0; } .cs-setup > .ots-card { border-color: transparent; border-radius: 14px; }
.cs-paper { display: none; }
@media (min-width: 900px) {
  .cs-setup { grid-template: auto / minmax(0, 1fr) 270px; gap: var(--ot-space-4) var(--ot-space-6); align-items: start; }
  .cs-setup > .ots-card { grid-area: 1 / 1; }
  .cs-paper { grid-area: 1 / 2; display: block; box-sizing: border-box; width: 250px; aspect-ratio: 8.5 / 11; margin: 14px auto 0; padding: 18px 16px; background: #fff; border-radius: 4px; box-shadow: 0 18px 40px rgb(0 0 0 / .35); transform: rotate(2deg); }
  .cs-paper b { display: block; width: 46%; height: 9px; background: #111; border-radius: 2px; margin-bottom: 14px; }
  .cs-paper div { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px 10px; }
  .cs-paper span { display: flex; flex-direction: column; gap: 5px; min-height: 58px; } .cs-paper strong { font: 700 12px/1 var(--ot-font-head); color: #111; padding-bottom: 3px; border-bottom: 2px solid var(--pos, #888); }
  .cs-paper i { height: 4px; border-radius: 2px; background: #c9c3ba; }
  .cs-paper em { display: block; height: 92px; margin-top: 14px; border-top: 2px solid #111; background: repeating-linear-gradient(#0000 0 11px, #ddd8d0 11px 12px); }
}
.cs-slots legend { color: var(--ot-text-2); font-size: var(--ot-text-sm); padding: 0 0 6px; }
.cs-slots legend small { color: var(--ot-muted); }
.cs-head .cs-printnote { flex: 1 0 100%; order: 3; font-size: var(--ot-text-sm); }
.cs-keep { display: flex; flex-wrap: wrap; flex: 1 0 100%; align-items: center; gap: var(--ot-space-2); } .cs-head .cs-keep p { flex: 1 0 100%; }
.cs-head .cs-back { background: transparent; color: #7a5200; border: 1px solid #b07a10; }
.cs-sheet { background: #fff; color: #111; border-radius: var(--ot-radius-md); padding: var(--ot-space-4) 18px; font-size: 13px; line-height: 1.35; }
.cs-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 16px; border-bottom: 2px solid #111; padding-bottom: 6px; margin-bottom: 8px; }
.cs-head h2 { margin: 0; font-size: 20px; }
.cs-head p { margin: 0; flex: 1; }
/* The wide screen's two rows are of these boxes; a phone and paper see only what is in them. */
.cs-facts, .cs-actions { display: contents; }
/* The white sheet's own ink in dark mode too: the page's label and link colors are light. */
.cs-head label, .cs-head .cs-keep p { color: inherit; }
.cs-head a, .ots-frame .cs-head a.ot-btn { color: #7a5200; }
.ots-frame .cs-head a.ot-btn { display: inline-flex; align-items: center; min-height: var(--ot-control); padding: 0; border: 0; background: none; box-shadow: none; font-weight: 600; text-decoration: underline; text-underline-offset: 3px; }
.cs-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 14px; }
@media (max-width: 720px) { .cs-grid { grid-template-columns: 1fr; } }
.cs-pos { break-inside: avoid; }
@media (min-width: 721px), print { .cs-place { grid-row: span 2; } }
.cs-pos h3 { margin: 0 0 2px; font-size: 13px; border-bottom: 1px solid #111; }
.cs-tier { margin: 2px 0; display: flex; flex-wrap: wrap; gap: 0 8px; align-items: baseline; }
.cs-tier b { display: inline-block; min-width: 1.4em; color: #fff; background: #111; text-align: center; border-radius: 3px; font-size: 11px; }
.cs-player small { color: #444; }
.cs-price, .cs-call { font-weight: 700; color: #111 !important; }
.ots-frame .cs-windows { display: table; width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 12px; }
.cs-windows caption { text-align: left; font-weight: 700; font-size: 13px; margin-bottom: 2px; }
.ots-frame .cs-windows th, .ots-frame .cs-windows td { color: #111; background: none; white-space: normal; font-weight: 400; font-size: 12px; text-transform: none; letter-spacing: 0; border: 1px solid #888; padding: 2px 5px; text-align: left; vertical-align: top; }
.ots-frame .cs-windows th[scope=row] { font-weight: 700; }
/* Not the page's own color for the row under the pointer: dark, with the sheet's black on it. */
.cs-windows tbody tr:hover { background: none; }
.cs-pick { white-space: nowrap; }
.cs-take { display: block; font-weight: 600; }
.cs-rough { margin-left: 2px; color: #555; font-weight: 700; }
.ots-frame .cs-windows thead th { font-weight: 700; background: #eee; }
.cs-mark { font-weight: 700; margin-right: 2px; }
.cs-mark-avoid { text-decoration: none; }
.cs-player[data-kept] :is(button, a, span, small) { color: var(--ot-muted); }
.cs-kept { font-weight: 700; }
.cs-calls { margin: 0 0 6px; font-size: 12px; } .cs-calls button { min-height: 44px; margin: -12px 0; padding: 0 8px; border: 0; background: none; color: #7a5200; font: inherit; text-decoration: underline; cursor: pointer; }
.cs-marks { margin: 0 0 6px; }
.cs-marks p { margin: 2px 0; font-size: 11px; }
.cs-hurt { font-weight: 700; }
.cs-foot { margin: 8px 0 0; font-size: 10.5px; color: #333; }
.cs-sheet .cs-dot-key { font-size: 12px; color: #555; }
@media screen and (max-width: 720px) { .cs-sheet .cs-dot-key { color: var(--ot-muted); } }
@media screen {
  .cs-sheet { padding: var(--ot-space-5); border-radius: 16px; font-size: var(--ot-text-base); line-height: 1.5; }
  .cs-head { align-items: center; } .cs-head h2 { flex: 1 0 100%; font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); }
  .cs-grid { gap: 20px 24px; } .cs-pos h3 { padding-bottom: 3px; border-bottom: 3px solid var(--pos, #111); font: 700 calc(20 * var(--ot-u))/1.1 var(--ot-font-head); }
  .cs-tier { margin: 0; padding: 5px 0; } .cs-tier + .cs-tier { border-top: 1px solid #e6e1d8; }
  .cs-windows caption { font: 700 calc(20 * var(--ot-u))/1.1 var(--ot-font-head); margin-bottom: 6px; } .cs-windows { margin-top: 24px !important; }
  .ots-frame .cs-windows th, .ots-frame .cs-windows td { padding: 7px 8px; border: 0; border-bottom: 1px solid #e6e1d8; font-size: calc(13 * var(--ot-u)); } .ots-frame .cs-windows thead th { background: #f4f0e8; }
  .cs-foot { font-size: calc(12 * var(--ot-u)); }
}
/* A name is a thing to tap: a full 24 px line of its own, so two lines' never overlap. */
@media screen { .cs-sheet .ot-tapname { display: inline-block; min-width: 24px; padding: 0; line-height: 24px; } }
/* In the picks table names run on as a list, so a name stays inline there: its comma can't
 * drop to a line of its own, and the padding keeps the 24 px to tap. */
@media screen { .cs-sheet .cs-windows td { line-height: 24px; } .cs-sheet .cs-windows .ot-tapname { display: inline; padding: 4px 0; line-height: inherit; } }
@media screen and (max-width: 720px) { .cs-sheet { padding: var(--ot-space-4); } .cs-head p { flex: 1 0 100%; } .cs-head button { flex: 1 1 0; } .ots-frame .cs-windows th, .ots-frame .cs-windows td { padding: 7px 5px; } }
@media screen and (min-width: 721px) {
  .cs-head { column-gap: 14px; row-gap: 10px; }
  .cs-head h2 { flex: 0 1 auto; }
  .cs-facts { display: flex; flex: 1 1 0; flex-wrap: wrap; align-items: baseline; gap: 0 12px; min-width: 260px; font-size: var(--ot-text-sm); }
  .cs-head .cs-facts p { flex: 0 1 auto; }
  .cs-spot-line { order: 1; }
  .cs-actions { display: flex; flex: 1 0 100%; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-3); order: 2; }
  .cs-actions .cs-keep { flex: 0 1 auto; }
  .cs-head .cs-actions .cs-keep p { flex: 0 1 auto; order: 1; font-size: var(--ot-text-sm); }
}
/* The names of the positions, to jump by: a phone only. */
.cs-jump { display: none; }
/* On a phone the sheet is read, not printed: the app's colors, one player a line, the tier's
 * number down the left edge. Paper keeps the white page above. */
@media screen and (max-width: 720px) {
  .cs-head button { flex: 1 1 auto; white-space: nowrap; }
  /* Two to a row under Print, so the players start a screen sooner. Large text gets one. */
  .cs-actions { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 8em), 1fr)); gap: var(--ot-space-2); align-items: center; flex: 1 0 100%; }
  .cs-actions > :first-child, .cs-actions > p, .cs-actions > a { grid-column: 1 / -1; }
  .cs-actions > a { order: 1; justify-content: center; }
  .cs-head .cs-actions button { white-space: normal; }
  .cs-head .cs-actions > :not(:first-child) { font-size: var(--ot-text-sm); }
  .cs-head .cs-actions > button:not(:first-child), .cs-actions .cs-keep button { padding-inline: var(--ot-space-2); }
  .cs-sheet { background: var(--ot-surface); color: var(--ot-text); }
  .cs-head { border-color: var(--ot-line-strong); }
  .cs-head .cs-back { color: var(--ot-text); border-color: var(--ot-line-strong); }
  .cs-head a, .ots-frame .cs-head a.ot-btn { color: var(--ot-link); }
  .cs-jump { display: flex; overflow-x: auto; position: sticky; top: 0; z-index: 2; gap: 4px; margin: 0 -4px 8px; padding: 4px; background: var(--ot-surface); border-bottom: 1px solid var(--ot-line); }
  .cs-jump a { flex: 1 0 0; min-width: min-content; min-height: 44px; display: flex; align-items: center; justify-content: center; border-radius: 8px; background: var(--ot-raised); color: var(--ot-text); font-weight: 700; text-decoration: none; }
  .cs-pos, .ots-frame .cs-windows { scroll-margin-top: 60px; }
  .cs-pos h3 { border-bottom-color: var(--pos, var(--ot-text)); }
  .cs-tier { display: block; position: relative; padding-left: 34px; }
  .cs-tier + .cs-tier { border-top-color: var(--ot-line-strong); }
  .cs-tier b { position: absolute; left: 0; top: 8px; min-width: 24px; line-height: 20px; background: var(--ot-text); color: var(--ot-bg); }
  .cs-out { padding-left: 0; } .cs-out b { position: static; display: inline-block; padding: 0 6px; }
  .cs-player { display: block; padding: 2px 0; font-size: calc(16 * var(--ot-u)); }
  .cs-player small, .cs-rough, .cs-foot { color: var(--ot-muted); }
  .cs-price, .cs-call { color: var(--ot-text) !important; } .cs-calls button { color: var(--ot-link); }
  .ots-frame .cs-windows th, .ots-frame .cs-windows td { color: var(--ot-text); border-bottom-color: var(--ot-line); }
  .ots-frame .cs-windows thead th { background: var(--ot-raised); }
}
.cs-mine { margin-bottom: 8px; break-inside: avoid; }
.cs-mine h3 { margin: 0 0 2px; font-size: 13px; border-bottom: 1px solid #111; }
.cs-mine ol { list-style: none; margin: 0; padding: 0; }
.cs-mine[data-two] ol { columns: 2; column-gap: 20px; }
.cs-mine li { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 6px; break-inside: avoid; }
.cs-mine-n { min-width: 1.6em; text-align: right; font-weight: 700; }
.cs-tick { align-self: center; box-sizing: border-box; width: .9em; height: .9em; border: 1px solid #111; }
.cs-mine small { color: #444; }
.cs-mine-note { font-style: italic; overflow-wrap: anywhere; }
.cs-mine p { margin: 2px 0; }
.cs-plan li { gap: 0 10px; }
.cs-plan-round { min-width: 6.5em; font-weight: 700; font-variant-numeric: tabular-nums; }
.cs-plan-choice { display: inline-flex; flex-wrap: wrap; align-items: baseline; gap: 0 4px; }
.cs-mine-switch { display: inline-flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; font-weight: 600; cursor: pointer; }
.cs-mine-switch input { width: 20px; height: 20px; margin: 0; }
.cs-mates { margin-top: 20px; }
.cs-mates h3 { margin: 0 0 4px; border-bottom: 1px solid currentColor; }
.cs-mates dl { margin: 0; } .cs-mates div { padding: 4px 0; break-inside: avoid; }
.cs-mates dt { font-weight: 700; } .cs-mates dd { margin: 0; overflow-wrap: anywhere; }
@media screen { .cs-mine h3, .cs-mates h3 { padding-bottom: 3px; border-bottom-width: 3px; font: 700 calc(20 * var(--ot-u))/1.1 var(--ot-font-head); } .cs-mine li { padding: 4px 0; } }
@media screen and (max-width: 720px) {
  .cs-mine h3 { border-bottom-color: var(--ot-text); }
  .cs-mine[data-two] ol { columns: 1; }
  .cs-mine small { color: var(--ot-muted); }
  .cs-mine-note { flex-basis: 100%; padding-left: 2.8em; }
  .cs-tick { border-color: var(--ot-text); }
}
.cs-money { break-inside: avoid; margin-top: 10px; }
.cs-money h3 { margin: 0; font-size: 13px; border-bottom: 1px solid #111; }
.cs-money p { margin: 4px 0; }
.cs-money ul { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 260px), 1fr)); gap: 0 14px; }
.cs-money li { display: flex; flex-wrap: wrap; align-items: center; gap: 0 6px; border-bottom: 1px solid #ccc; min-width: 0; }
.cs-money li small { flex: 1; min-width: 8em; color: #444; }
@media screen { .cs-money li small { order: 1; flex-basis: 100%; padding-bottom: 4px; } .cs-money li strong { font-size: var(--ot-text-base); } }
.cs-money-starts { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.cs-money-starts button, .cs-money-steps button { min-width: 44px; min-height: 44px; border: 1px solid #b07a10; border-radius: var(--ot-radius-md); background: transparent; color: #7a5200; font-weight: 700; cursor: pointer; }
.cs-money-starts button { padding: 0 var(--ot-space-3); }
.cs-money-steps { display: flex; gap: 4px; margin: 2px 0 2px auto; }
.cs-money-steps button:disabled { border-color: #ccc; color: #888; cursor: default; }
@media screen and (max-width: 720px) {
  .cs-money h3, .cs-money li { border-color: var(--ot-line-strong); }
  .cs-money li small { color: var(--ot-muted); }
  .cs-money-starts button, .cs-money-steps button { color: var(--ot-text); border-color: var(--ot-line-strong); }
  .cs-money-steps button:disabled { color: var(--ot-muted); border-color: var(--ot-line); }
}
@page { size: letter portrait; margin: 0.4in; }
@media print {
  html, body { background: #fff !important; }
  body * { visibility: hidden; }
  .cs-sheet, .cs-sheet * { visibility: visible; }
  .cs-noprint { display: none !important; }
  .cs-sheet .ot-tapname { padding: 0; color: inherit; text-decoration: none; }
  .cs-sheet { position: absolute; inset: 0 auto auto 0; width: 100%; padding: 0; border-radius: 0; font-size: 8.5pt; line-height: 1.2; }
  .cs-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 4px 10px; }
  .ots-frame .cs-windows { font-size: 8.5pt; page-break-inside: avoid; }
  .cs-money ul { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 10px; }
  .cs-money li small { min-width: 0; }
  .cs-tier b { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  /* A sheet with "My list" prints tighter, so up to 15 names add no page (#2538). */
  .cs-sheet:has(.cs-mine) { line-height: 1.08; }
  .cs-sheet:has(.cs-mine) .cs-tier { margin: 0; }
  .ots-frame .cs-sheet:has(.cs-mine) .cs-windows th, .ots-frame .cs-sheet:has(.cs-mine) .cs-windows td { padding: 0 4px; font-size: 8pt; }
  .cs-sheet:has(.cs-mine) :is(.cs-marks, .cs-mine) { margin-bottom: 3px; }
  .cs-sheet:has(.cs-mine) .cs-foot { margin-top: 3px; }
  .cs-mine li { padding: 0; font-size: 8pt; line-height: 1.08; }
  .cs-tick { width: .8em; height: .8em; }
  .cs-mates { margin: 0; break-before: page; font-size: 11pt; line-height: 1.35; }
}
`;
