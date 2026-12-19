/** The practice page's own styles (the dashboard's and the panel's come first). */
export const PRACTICE_CSS = `
#app:has(.otp-draft), #app:has(.otp-setup-wrap) { height: auto; min-height: 100dvh; }
.otp-wait { margin: auto; color: #a7b1bf; }
.otp-setup-wrap { width: 100%; max-width: 560px; margin: 0 auto; padding: 24px 0; }
.otp-title { margin: 0 22px; font-size: 26px; display: flex; gap: 10px; align-items: center; }
.otp-title svg { color: #ffb224; }
.otp-setup { max-width: 560px; }
.otp-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.otp-setup select { height: 48px; border-radius: 12px; border: 1px solid #2a323d; background: #171c23; color: #eef1f5; padding: 0 12px; font: inherit; }
.otp-setup select:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otp-modes { display: flex; gap: 8px; }
.otd-setup .otp-mode { flex: 1; height: 44px; background: #171c23; color: #eef1f5; border: 1px solid #2a323d; font-weight: 600; }
.otd-setup .otp-mode.otp-on { background: #2a2210; border-color: #ffb224; color: #ffd27a; }
.otd-setup .otp-secondary, .otp-secondary { height: 44px; border-radius: 12px; border: 1px solid #3a4553; background: #171c23; color: #eef1f5; font: inherit; font-weight: 600; cursor: pointer; padding: 0 14px; }
.otp-league { display: flex; flex-direction: column; gap: 14px; }
.otd-setup button:disabled { opacity: .55; cursor: default; }
.otp-draft { width: 100%; max-width: 1180px; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 480px); gap: 16px; padding: 16px; box-sizing: border-box; align-items: start; }
.otp-advice > .otc { border: 1px solid #2a323d; border-radius: 16px; position: sticky; top: 16px; max-height: calc(100dvh - 32px); }
@media (max-width: 860px) { .otp-draft { grid-template-columns: 1fr; padding: 10px; } .otp-advice { order: -1; } .otp-advice > .otc { position: static; max-height: 70dvh; } }
.otp-board { background: #12171d; border: 1px solid #2a323d; border-radius: 16px; padding: 16px; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.otp-head { display: flex; justify-content: space-between; align-items: center; }
.otp-head h1 { margin: 0; font-size: 20px; }
.otp-status { padding: 12px 14px; border-radius: 12px; background: #171c23; color: #cfd6df; }
.otp-yours { background: #2a2210; color: #ffd27a; border: 1px solid #ffb224; }
.otp-done { background: #10241a; color: #9be3b5; border: 1px solid #2f8f5b; }
.otp-note { margin: 0; color: #a7b1bf; font-size: 13px; }
.otp-filters { display: flex; flex-direction: column; gap: 8px; }
.otp-filters input { height: 44px; border-radius: 12px; border: 1px solid #2a323d; background: #171c23; color: #eef1f5; padding: 0 14px; font: inherit; }
.otp-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.otp-chips button { min-height: 36px; min-width: 44px; border-radius: 18px; border: 1px solid #2a323d; background: #171c23; color: #cfd6df; font: inherit; font-size: 14px; cursor: pointer; }
.otp-chips button[aria-pressed="true"] { background: #ffb224; color: #1a1304; border-color: #ffb224; font-weight: 700; }
.otp-players, .otp-picks ol { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.otp-players { max-height: 52dvh; overflow-y: auto; border: 1px solid #222a33; border-radius: 12px; }
.otp-players li, .otp-picks li { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-bottom: 1px solid #1d242c; }
.otp-players li:last-child, .otp-picks li:last-child { border-bottom: 0; }
.otp-name { flex: 1; min-width: 0; display: flex; flex-direction: column; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otp-name small { font-weight: 400; color: #a7b1bf; font-size: 13px; }
.otp-pos { min-width: 38px; text-align: center; font-size: 12px; font-weight: 700; border-radius: 6px; padding: 3px 0; background: #2a323d; color: #eef1f5; }
.otp-pos[data-pos="QB"] { background: #5b2c3a; } .otp-pos[data-pos="RB"] { background: #1f4d3a; } .otp-pos[data-pos="WR"] { background: #1f3f5f; } .otp-pos[data-pos="TE"] { background: #5a4220; } .otp-pos[data-pos="K"], .otp-pos[data-pos="DEF"] { background: #3a3a48; }
.otp-players button { height: 36px; padding: 0 14px; border-radius: 10px; border: 0; background: #ffb224; color: #1a1304; font: inherit; font-weight: 700; cursor: pointer; }
.otp-players button:disabled { background: #2a323d; color: #77818e; cursor: default; }
.otp-players button:focus-visible, .otp-chips button:focus-visible, .otp-secondary:focus-visible, .otp-filters input:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otp-picks h2 { margin: 4px 0 6px; font-size: 15px; color: #a7b1bf; }
.otp-picks .otp-me { background: #1b1a12; }
@media (pointer: coarse) { .otp-chips button, .otp-players button { min-height: 44px; } }
.otp-no { min-width: 40px; color: #a7b1bf; font-size: 13px; font-variant-numeric: tabular-nums; }
.otp-empty { color: #a7b1bf; }
.otp-auction { display: flex; flex-direction: column; gap: 10px; }
.otp-money { margin: 0; color: #cfd6df; }
.otp-money strong { color: #ffd27a; }
.otp-block { display: flex; flex-direction: column; gap: 10px; padding: 12px 14px; border-radius: 12px; background: #2a2210; border: 1px solid #ffb224; color: #ffe2a6; }
.otp-block p { margin: 0; }
.otp-most { display: flex; flex-direction: column; gap: 6px; font-size: 14px; color: #cfd6df; }
.otp-most input { height: 44px; max-width: 200px; border-radius: 12px; border: 1px solid #2a323d; background: #171c23; color: #eef1f5; padding: 0 14px; font: inherit; }
.otp-actions { display: flex; gap: 8px; }
.otp-actions button[type="submit"] { height: 44px; padding: 0 20px; border-radius: 12px; border: 0; background: #ffb224; color: #1a1304; font: inherit; font-weight: 700; cursor: pointer; }
.otp-actions button:disabled { opacity: .55; cursor: default; }
.otp-most input:focus-visible, .otp-actions button:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
`;
