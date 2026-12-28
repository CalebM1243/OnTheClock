/** Styles of the three shared page pieces: the title (`PageTitle`), the loading shapes
 * (`Skeleton`) and the empty page (`Empty`). Only tokens from tokens.ts; nothing here
 * restyles a shared class. */
export const PIECES_CSS = `
.ots-frame > .ots-card.ots-gate { align-self: center; width: 100%; max-width: 560px; }
.ots-gate { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-2); text-align: center; padding-top: var(--ot-space-6); padding-bottom: var(--ot-space-6); }
.ots-gate h2, .ots-gate p { margin: 0; max-width: 40ch; text-wrap: balance; }
.ots-gate .otd-setup { width: 100%; max-width: 360px; margin: var(--ot-space-2) 0 0; padding: 0; }
.ots-gate-art { width: 64px; height: 64px; fill: none; stroke: currentColor; stroke-width: 3; stroke-linecap: round; stroke-linejoin: round; }
.ots-gate-knob { fill: var(--ot-accent-mark); stroke: none; }
.ots-problem { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-6) var(--ot-space-4); text-align: center; background: var(--ot-surface); border-radius: var(--ot-radius-lg); color: var(--ot-text-2); box-shadow: var(--ot-card-shadow); }
:is(.ots-card, .otv) .ots-problem { box-shadow: none; }
.ots-problem h2 { margin: 0; font-size: var(--ot-text-lg); line-height: 1.25; color: var(--ot-text); }
.ots-problem p { margin: 0; text-wrap: balance; max-width: 40ch; font-size: var(--ot-text-md); overflow-wrap: anywhere; }
.ots-problem .ots-problem-code { font-size: var(--ot-text-xs); color: var(--ot-muted); }
.ots-problem-row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-2) 0; color: var(--ot-text-2); font-size: var(--ot-text-md); }
.ots-title { margin: 0; }
.ots-title :is(h1, h2) { margin: 0; font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); color: var(--ot-text); overflow-wrap: anywhere; }
.ots-title:has(.ot-help) { display: flex; flex-wrap: wrap; align-items: center; column-gap: var(--ot-space-2); }
.ots-title:has(.ot-help) p { flex-basis: 100%; }
.ots-title:has(.ot-help) h1 { min-width: 0; max-width: calc(100% - 44px - var(--ot-space-2)); }
.ot-help { display: inline-flex; flex: none; align-items: center; justify-content: center; width: 44px; height: 44px; margin: -6px 0; padding: 0; border: 0; background: transparent; color: var(--ot-muted); font: 700 var(--ot-text-base)/1 var(--ot-font-head); cursor: pointer; }
.ot-help::before { content: ""; position: absolute; width: 24px; height: 24px; border: 1.5px solid currentColor; border-radius: 50%; }
.ot-help { position: relative; }
.ot-help:hover { color: var(--ot-text); }
@media print { .ot-help { display: none; } }
.ots-title p { margin: var(--ot-space-1) 0 0; color: var(--ot-muted); font-size: var(--ot-text-base); }
.ots-skel { display: flex; flex-direction: column; gap: var(--ot-space-3); width: 100%; box-sizing: border-box; }
.ots-skel-card, .ots-skel-rows { background: var(--ot-surface); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-lg); padding: var(--ot-space-4); display: flex; flex-direction: column; gap: var(--ot-space-3); box-sizing: border-box; }
.ots-skel-card { min-height: 168px; }
.ots-skel-bar, .ots-skel-disc { background: var(--ot-waiting); border-radius: var(--ot-radius-sm); }
.ots-skel-bar { height: 12px; }
.ots-skel .ots-status { display: block; text-align: left; padding: 0; margin: 0; font-size: var(--ot-text-base); }
.ots-skel-w30 { width: 30%; }
.ots-skel-w70 { width: 70%; }
.ots-skel-big { flex: 1 1 48px; border-radius: var(--ot-radius-md); }
.ots-skel-row { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; }
.ots-skel-row + .ots-skel-row { border-top: 1px solid var(--ot-line); }
.ots-skel-disc { width: 40px; height: 40px; border-radius: var(--ot-radius-pill); flex: none; }
.ots-skel-lines { flex: 1 1 auto; display: flex; flex-direction: column; gap: var(--ot-space-2); min-width: 0; }
.ots-skel-lines .ots-skel-bar:first-child { width: 60%; }
.ots-skel-lines .ots-skel-bar:last-child { width: 36%; }
.ots-skel-num { width: 56px; height: 24px; flex: none; }
/* step-start: with no wait the very first frame has them, never an empty one. */
.ots-skel-wait { opacity: 0; animation: ots-skel-in 1ms step-start var(--skel-wait, 200ms) forwards; }
.ots-skel-wait .ots-skel-bar, .ots-skel-wait .ots-skel-disc { animation: ots-skel-pulse 1.6s ease-in-out infinite; }
@keyframes ots-skel-in { to { opacity: 1; } }
@keyframes ots-skel-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.55; } }
/* site/base.ts stops every animation here, so the shapes show at once instead of never. */
@media (prefers-reduced-motion: reduce) { .ots-skel-wait { opacity: 1; } .ots-skel-wait .ots-skel-bar, .ots-skel-wait .ots-skel-disc { animation: none; } }
.ots-loading { display: flex; flex-direction: column; gap: var(--ot-space-3); align-items: center; }
.ots-loading > p { margin: 0; color: var(--ot-muted); text-align: center; }
.ots-empty { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-3); text-align: center; padding: var(--ot-space-6) var(--ot-space-4); }
.ots-empty svg { width: 128px; height: auto; color: var(--ot-muted); }
.ots-empty h2 { margin: var(--ot-space-2) 0 0; font-size: var(--ot-text-lg); font-weight: 700; }
.ots-empty-art { display: grid; gap: 8px; width: min(240px, 100%); }
.ots-empty-art i { height: 36px; border-radius: var(--ot-radius-md); border: 1.5px dashed var(--ot-line-strong); background: radial-gradient(circle at 20px 50%, var(--ot-line-strong) 9px, transparent 9.5px), linear-gradient(var(--ot-line-strong), var(--ot-line-strong)) 40px 50% / 46% 6px no-repeat; }
.ots-empty-art i:nth-child(2) { opacity: .7; } .ots-empty-art i:nth-child(3) { opacity: .4; }
.ots-empty > a:not(.ot-btn) { display: inline-flex; align-items: center; min-height: 44px; padding: 0 var(--ot-space-3); }
.ots-empty p { margin: 0; color: var(--ot-muted); max-width: 36ch; }
`;
