/** The practice page's own styles (the dashboard's and the panel's come first). */
export const PRACTICE_CSS = `
#app:has(.otp-draft), #app:has(.otp-setup-wrap) { height: auto; min-height: 100dvh; }
.otp-wait { margin: auto; color: var(--ot-muted); }
.otp-setup-wrap { width: 100%; max-width: 560px; margin: 0 auto; }
.otp-setup { max-width: 560px; }
.otp-setup-wrap > .otd-setup { padding: var(--ot-space-2) 0 0; }
.otp-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.otp-setup select { height: 48px; border-radius: 12px; border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text); padding: 0 12px; font: inherit; }
.otp-setup select:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-modes { display: flex; align-self: stretch; }
.otd-setup .otp-modes button { flex: 1 1 auto; min-width: 0; height: auto; min-height: 44px; padding: 0 var(--ot-space-2); border-radius: var(--ot-radius-sm); background: transparent; color: var(--ot-text-2); font-size: var(--ot-text-sm); white-space: nowrap; }
.otd-setup .otp-modes button[aria-checked="true"] { background: var(--ot-text); color: var(--ot-bg); }
.otd-setup .otp-secondary, .otp-secondary { height: 44px; border-radius: 12px; border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; padding: 0 14px; }
.otp-league { display: flex; flex-direction: column; gap: 14px; }
.otd-setup button:disabled { opacity: .55; cursor: default; }
.otp-draft { width: 100%; max-width: 1180px; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 480px); gap: 16px; padding: 16px; box-sizing: border-box; align-items: start; }
.otp-advised { margin: 8px 0 0; }
.otp-advised button { width: 100%; min-height: 48px; border-radius: 12px; border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; padding: 0 14px; }
.otp-advised button:disabled { background: var(--ot-line); color: var(--ot-faint); cursor: default; }
.otp-advised button:focus-visible { outline: 2px solid var(--ot-text); outline-offset: 2px; }
.otp-advice { position: sticky; top: 16px; max-height: calc(100dvh - 32px); display: flex; flex-direction: column; min-height: 0; }
.otp-advice > .otc { border: 1px solid var(--ot-line); border-radius: 16px; flex: 1 1 auto; height: auto; min-height: 0; }
.otp-advice > .otp-advised { flex: 0 0 auto; }
@media (max-width: 860px) { .otp-draft { grid-template-columns: 1fr; padding: 10px; } .otp-advice { order: -1; position: static; max-height: none; display: block; } .otp-advice > .otc { height: 100%; max-height: 70dvh; } }
/* The panel's own short-window rule (it scrolls as one) is for the extension; here the panel sits in a box of limited height and keeps scrolling inside it. */
@media (max-height: 479px) { .otp-advice > .otc { overflow-y: hidden; } .otp-advice > .otc .otc-body, .otp-advice > .otc .otc-sheet { flex: 1 1 auto; overflow-y: auto; } }
.otp-board { background: var(--ot-inset); border: 1px solid var(--ot-line); border-radius: 16px; padding: 16px; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.otp-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; }
.otp-head h1 { margin: 0; font-size: 20px; }
.otp-status { padding: 12px 14px; border-radius: 12px; background: var(--ot-surface); color: var(--ot-text-2); }
.otp-yours { background: var(--ot-accent-bg); color: var(--ot-accent-text); border: 1px solid var(--ot-accent); }
.otp-done { background: var(--ot-good-bg); color: var(--ot-good); border: 1px solid var(--ot-good-line); }
.otp-note { margin: 0; color: var(--ot-muted); font-size: 13px; }
.otp-filters { display: flex; flex-direction: column; gap: 8px; }
.otp-filters input { height: 44px; border-radius: 12px; border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text); padding: 0 14px; font: inherit; }
.otp-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.otp-chips button { min-height: 36px; min-width: 44px; border-radius: 18px; border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text-2); font: inherit; font-size: 14px; cursor: pointer; }
.otp-chips button[aria-pressed="true"] { background: var(--ot-accent); color: var(--ot-accent-ink); border-color: var(--ot-accent); font-weight: 700; }
.otp-players, .otp-picks ol { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otp-players { max-height: 52dvh; overflow-y: auto; border: 1px solid var(--ot-line); border-radius: 12px; }
.otp-players li, .otp-picks li { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-bottom: 1px solid var(--ot-line); }
.otp-players li:last-child, .otp-picks li:last-child { border-bottom: 0; }
.otp-name { flex: 1; min-width: 0; display: flex; flex-direction: column; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otp-name small { font-weight: 400; color: var(--ot-muted); font-size: 13px; }
.otp-pos { min-width: 38px; text-align: center; font-size: 12px; font-weight: 700; border-radius: 6px; padding: 3px 0; background: var(--ot-line); color: var(--ot-text); }
.otp-pos[data-pos="QB"] { background: #5b2c3a; } .otp-pos[data-pos="RB"] { background: #1f4d3a; } .otp-pos[data-pos="WR"] { background: #1f3f5f; } .otp-pos[data-pos="TE"] { background: #5a4220; } .otp-pos[data-pos="K"], .otp-pos[data-pos="DEF"] { background: #3a3a48; }
.otp-players button { height: 36px; padding: 0 14px; border-radius: 10px; border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otp-players button:disabled { background: var(--ot-line); color: var(--ot-faint); cursor: default; }
.otp-players button:focus-visible, .otp-chips button:focus-visible, .otp-secondary:focus-visible, .otp-filters input:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-picks h2 { margin: 4px 0 6px; font-size: 15px; color: var(--ot-muted); }
.otp-picks .otp-me { background: var(--ot-accent-bg); }
@media (pointer: coarse) { .otp-chips button, .otp-players button { min-height: 44px; } }
.otp-no { min-width: 40px; color: var(--ot-muted); font-size: 13px; font-variant-numeric: tabular-nums; }
.otp-empty { color: var(--ot-muted); }
.otp-auction { display: flex; flex-direction: column; gap: 10px; }
.otp-money { margin: 0; color: var(--ot-text-2); }
.otp-money strong { color: var(--ot-accent-text); }
.otp-block { display: flex; flex-direction: column; gap: 10px; padding: 12px 14px; border-radius: 12px; background: var(--ot-accent-bg); border: 1px solid var(--ot-accent); color: var(--ot-accent-text); }
.otp-block p { margin: 0; }
.otp-most { display: flex; flex-direction: column; gap: 6px; font-size: 14px; color: var(--ot-text-2); }
.otp-most input { height: 44px; max-width: 200px; border-radius: 12px; border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text); padding: 0 14px; font: inherit; }
.otp-actions { display: flex; gap: 8px; }
.otp-actions button[type="submit"] { height: 44px; padding: 0 20px; border-radius: 12px; border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otp-actions button:disabled { opacity: .55; cursor: default; }
.otp-most input:focus-visible, .otp-actions button:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-who { display: flex; flex-direction: column; gap: 8px; }
.otp-restart { display: flex; flex-direction: column; gap: 8px; padding: 12px 14px; margin-bottom: 12px; border-radius: 12px; background: var(--ot-accent-bg); border: 1px solid var(--ot-accent); color: var(--ot-accent-text); }
.otp-restart p { margin: 0; }
.otp-restart button { min-height: 48px; border-radius: 12px; border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; padding: 0 14px; }
.otp-enter { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; align-items: center; }
.otp-enter input { height: 52px; border-radius: 12px; border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); padding: 0 14px; font: inherit; font-size: 18px; min-width: 0; }
.otp-enter button { height: 52px; padding: 0 18px; border-radius: 12px; border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otp-enter button:disabled { background: var(--ot-line); color: var(--ot-faint); cursor: default; }
.otp-enter input:focus-visible, .otp-enter button:focus-visible, .otp-restart button:focus-visible, .otp-undo button:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
.otp-takes { grid-column: 1 / -1; margin: 0; min-height: 22px; color: var(--ot-text-2); }
.otp-undo .otp-secondary { width: 100%; }
.otp-undo .otp-secondary:disabled { opacity: .55; cursor: default; }
.otp-confirm { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.otp-confirm span { flex: 1 1 100%; }
.otp-idp { display: flex; flex-direction: column; gap: 8px; }
.otp-idp p { margin: 0; }
.otp-confirm button, .otp-restart .otp-quiet { min-height: 44px; border-radius: 12px; border: 1px solid var(--ot-line-strong); background: var(--ot-surface); color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; padding: 0 14px; }
.otp-undo { display: flex; flex-wrap: wrap; gap: 8px; }
.otp-undo .otp-secondary { flex: 1 1 auto; width: auto; }
`;
