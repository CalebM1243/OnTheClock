/** The board's open squares that say something, their switch and their card. A guess is
 * quieter than a pick: dashed, on the empty square's own ground. */
export const LIKELY_CSS = `
.otp-board-grid td[data-guess] { outline: 1px dashed var(--ot-muted); outline-offset: -3px; }
.otp-guess { display: flex; flex-direction: column; justify-content: center; width: 100%; min-height: 48px; margin: 0; padding: 0; border: 0; background: none; color: var(--ot-text-2); font: inherit; text-align: left; }
button.otp-guess { cursor: pointer; }
.otp-guess-name { display: block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otp-guess-detail { font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otp-guess .otp-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.otp-likely-switch { display: flex; flex: none; align-self: flex-start; align-items: center; gap: 8px; min-height: 44px; margin: 0 12px; color: var(--ot-text); font-size: var(--ot-text-sm); cursor: pointer; }
.otp-likely-switch input { width: 18px; height: 18px; accent-color: var(--ot-accent-mark); }
.otp-likely-card { display: grid; flex: none; grid-template-columns: 1fr auto; gap: 4px 12px; align-items: center; margin: 0 0 8px; padding: 10px 12px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: var(--ot-surface); font-size: var(--ot-text-sm); }
.otp-likely-card h2 { margin: 0; font-size: var(--ot-text-sm); }
.otp-likely-card button { min-height: 44px; padding: 0 12px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); background: var(--ot-inset); color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; }
.otp-likely-card ol, .otp-likely-card p { grid-column: 1 / -1; margin: 0; }
.otp-likely-card ol { padding-left: 20px; }
.otp-likely-card p { color: var(--ot-text-2); }
@media (forced-colors: active) { .otp-board-grid td[data-guess] { outline: 1px dashed CanvasText; } }
`;
