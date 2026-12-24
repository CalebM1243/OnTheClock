/** Styles of the three shared page pieces: the title (`PageTitle`), the loading shapes
 * (`Skeleton`) and the empty page (`Empty`). Only tokens from tokens.ts; nothing here
 * restyles a shared class. */
export const PIECES_CSS = `
.ots-title { margin: 0; }
.ots-title h1 { margin: 0; font-family: var(--ot-font); font-size: 32px; line-height: 1.1; font-weight: 700; letter-spacing: -0.01em; color: var(--ot-text); overflow-wrap: anywhere; }
.ots-title p { margin: var(--ot-space-1) 0 0; color: var(--ot-muted); font-size: var(--ot-text-base); }
.ots-skel { display: flex; flex-direction: column; gap: var(--ot-space-3); width: 100%; box-sizing: border-box; }
.ots-skel-card, .ots-skel-rows { background: var(--ot-surface); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-lg); padding: var(--ot-space-4); display: flex; flex-direction: column; gap: var(--ot-space-3); box-sizing: border-box; }
.ots-skel-card { min-height: 168px; }
.ots-skel-bar, .ots-skel-disc { background: var(--ot-raised); border-radius: var(--ot-radius-sm); }
.ots-skel-bar { height: 12px; }
.ots-skel-w30 { width: 30%; }
.ots-skel-w70 { width: 70%; }
.ots-skel-big { height: 48px; border-radius: var(--ot-radius-md); }
.ots-skel-row { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; }
.ots-skel-row + .ots-skel-row { border-top: 1px solid var(--ot-line); }
.ots-skel-disc { width: 40px; height: 40px; border-radius: 50%; flex: none; }
.ots-skel-lines { flex: 1 1 auto; display: flex; flex-direction: column; gap: var(--ot-space-2); min-width: 0; }
.ots-skel-lines .ots-skel-bar:first-child { width: 60%; }
.ots-skel-lines .ots-skel-bar:last-child { width: 36%; }
.ots-skel-num { width: 56px; height: 24px; flex: none; }
.ots-skel-wait { opacity: 0; animation: ots-skel-in 1ms linear 200ms forwards; }
.ots-skel-wait .ots-skel-bar, .ots-skel-wait .ots-skel-disc { animation: ots-skel-pulse 1.6s ease-in-out infinite; }
@keyframes ots-skel-in { to { opacity: 1; } }
@keyframes ots-skel-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.55; } }
@media (prefers-reduced-motion: reduce) { .ots-skel-wait .ots-skel-bar, .ots-skel-wait .ots-skel-disc { animation: none; } }
.ots-loading { display: flex; flex-direction: column; gap: var(--ot-space-3); align-items: center; }
.ots-loading > p { margin: 0; color: var(--ot-muted); text-align: center; }
.ots-empty { display: flex; flex-direction: column; align-items: center; gap: var(--ot-space-3); text-align: center; padding: var(--ot-space-6) var(--ot-space-4); }
.ots-empty svg { width: 128px; height: auto; color: var(--ot-muted); }
.ots-empty h2 { margin: var(--ot-space-2) 0 0; font-size: var(--ot-text-lg); font-weight: 700; }
.ots-empty > a:not(.ot-btn) { display: inline-flex; align-items: center; min-height: 44px; padding: 0 var(--ot-space-3); }
.ots-empty p { margin: 0; color: var(--ot-muted); max-width: 36ch; }
`;
