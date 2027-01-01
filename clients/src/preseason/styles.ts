/** The preseason page's own styles, over the frame and cards. */
export const PRESEASON_CSS = `
.otpre h2 { margin: 0 0 var(--ot-space-3); font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); }
.otpre-warning { margin: 0 0 var(--ot-space-4); color: var(--ot-muted); }
.otpre { display: grid; gap: var(--ot-space-4); grid-template-columns: minmax(0, 1fr); }
.otpre-choose { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; }
.otpre-first { display: flex; gap: var(--ot-space-2); align-items: center; min-height: 44px; }
.otpre-men { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); column-gap: var(--ot-space-4); border-top: 1px solid var(--ot-line); }
.otpre-man { display: flex; align-items: center; gap: var(--ot-space-3); margin-top: -1px; padding: var(--ot-space-3) 0; border-top: 1px solid var(--ot-line); min-width: 0; }
.otpre-name { display: flex; flex-direction: column; gap: 2px; min-width: 0; overflow-wrap: anywhere; }
/* The club's link keeps a finger's height without making the line taller. */
.otpre-name .ot-club { margin: -14px 0; justify-content: flex-start; }
.otpre-did { display: flex; flex-wrap: wrap; gap: 0 var(--ot-space-3); font-size: var(--ot-text-sm); }
.ots-frame details.otpre-fold.ots-card > summary { padding: var(--ot-space-2) 0; }
.otpre-head { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.ont-logo + .otpre-head { margin-left: var(--ot-space-2); }
.otpre-title { font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.otpre-top { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 400; }
.otpre .ot-btn { margin-top: var(--ot-space-3); }
`;
