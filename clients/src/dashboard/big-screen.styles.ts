/** The big screen's styles (`dashboard/BigScreen.tsx`): the whole window, read from a couch.
 * The board's cells are sized by the screen (`--big-cell`), its text in four steps with them. */
export const BIG_SCREEN_CSS = `
.otd-big { width: 100vw; height: 100vh; height: 100dvh; max-width: none; max-height: none; margin: 0; padding: 0; border: 0; overflow: hidden; background: var(--ot-bg); color: var(--ot-text); font: 400 var(--ot-text-base)/1.35 var(--ot-font); }
.otd-big::backdrop { background: var(--ot-bg); }
.otd-big-fill { position: relative; display: flex; flex-direction: column; gap: var(--ot-space-3); width: 100%; height: 100%; box-sizing: border-box; padding: var(--ot-space-4) 20px; background: var(--ot-bg); }
.otd-big-top { display: flex; align-items: flex-end; justify-content: space-between; gap: var(--ot-space-5); min-height: 104px; padding-right: 130px; }
.otd-big-who { display: flex; flex-direction: column; min-width: 0; flex: 1 1 0; }
.otd-big-label { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-lg); font-weight: 600; }
.otd-big-name { margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-family: var(--ot-font-head); font-size: var(--ot-text-hero); font-weight: 700; line-height: 1.05; }
.otd-big-time { font-family: var(--ot-font-head); font-size: var(--ot-text-giant); font-weight: 700; line-height: 1; font-variant-numeric: tabular-nums; white-space: nowrap; }
.otd-big-side { display: flex; flex-direction: column; align-items: flex-end; min-width: 0; max-width: 34%; font-size: var(--ot-text-xl); }
.otd-big-side span { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otd-big-side span + span { color: var(--ot-muted); }
.otd-big-lost { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-md); }
.otd-big-board { flex: 1 1 0; min-height: 0; }
.otd-big .otp-grid-box { height: 100%; max-height: none; }
.otd-big .otp-board-grid { --cell: var(--big-cell); }
.otd-big .otp-board-grid td { height: 56px; padding: 4px 6px; }
.otd-big .otp-face { width: 22px; height: 22px; }
.otd-big [data-step="m"] .otp-board-grid { font-size: var(--ot-text-base); }
.otd-big [data-step="m"] .otp-face { width: 32px; height: 32px; }
.otd-big [data-step="l"] .otp-board-grid { font-size: var(--ot-text-lg); }
.otd-big [data-step="l"] .otp-board-grid td { height: 76px; }
.otd-big [data-step="l"] .otp-face { width: 44px; height: 44px; }
.otd-big [data-step="l"] .otp-board-grid th, .otd-big [data-step="l"] .otp-cell-line { font-size: var(--ot-text-base); }
.otd-big [data-step="xl"] .otp-board-grid { font-size: var(--ot-text-xl); }
.otd-big [data-step="xl"] .otp-board-grid td { height: 100px; }
.otd-big [data-step="xl"] .otp-face { width: 64px; height: 64px; }
.otd-big [data-step="xl"] .otp-board-grid th, .otd-big [data-step="xl"] .otp-cell-line { font-size: var(--ot-text-md); }
.otd-big-pick { position: absolute; left: 0; right: 0; bottom: var(--ot-space-7); display: flex; justify-content: center; pointer-events: none; }
.otd-big-card { display: flex; align-items: center; gap: var(--ot-space-5); max-width: min(900px, 90vw); box-sizing: border-box; padding: var(--ot-space-5) var(--ot-space-7); border: 2px solid var(--ot-accent-mark); border-radius: var(--ot-radius-lg); background: var(--ot-surface); box-shadow: 0 12px 48px rgba(0, 0, 0, 0.5); }
.otd-big-card .op-pic { --d: 128px; }
.otd-big-card div { min-width: 0; }
.otd-big-card p { margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--ot-text-xl); color: var(--ot-muted); }
.otd-big-card p.otd-big-player { font-family: var(--ot-font-head); font-size: var(--ot-text-hero); font-weight: 700; line-height: 1.05; color: var(--ot-text); }
@media (prefers-reduced-motion: no-preference) { .otd-big-card { animation: otd-big-in var(--ot-slow) ease-out; } }
@keyframes otd-big-in { from { opacity: 0; transform: translateY(24px); } }
.otd-big-sound { position: absolute; bottom: var(--ot-space-2); right: 20px; z-index: 3; }
.otd-big[data-idle] .otd-big-sound:not(:focus-within) { opacity: 0; }
.otd-big-close { position: absolute; top: var(--ot-space-4); right: 20px; z-index: 3; }
.otd-big[data-idle] { cursor: none; }
.otd-big[data-idle] .otd-big-close:not(:focus-visible) { opacity: 0; }
@media (prefers-reduced-motion: no-preference) { .otd-big-close { transition: opacity var(--ot-slow) ease-out; } }
`;
