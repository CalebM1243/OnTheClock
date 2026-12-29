/** The preseason page's own styles, over the frame and cards. */
export const PRESEASON_CSS = `
.otpre h2 { margin: 0 0 var(--ot-space-3); font: 700 var(--ot-text-title)/1.1 var(--ot-font-head); }
.otpre-warning { margin: 0 0 var(--ot-space-4); color: var(--ot-muted); }
.otpre { display: grid; gap: var(--ot-space-4); grid-template-columns: minmax(0, 1fr); }
.otpre-choose { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); align-items: center; }
.otpre-first { display: flex; gap: var(--ot-space-2); align-items: center; min-height: 44px; }
.otpre-men { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 300px), 1fr)); column-gap: var(--ot-space-4); }
.otpre-man { padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); min-width: 0; }
.otpre-man p { margin: 0; }
.otpre-who { display: flex; align-items: center; gap: var(--ot-space-3); }
.otpre-name { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otpre-meta { display: flex; align-items: center; gap: var(--ot-space-2); }
.otpre-did { display: flex; flex-wrap: wrap; gap: var(--ot-space-1) var(--ot-space-3); font-size: var(--ot-text-sm); }
.otpre-club summary, .otpre-sat summary { cursor: pointer; min-height: var(--ot-control); }
.otpre-title { display: inline-flex; align-items: center; gap: var(--ot-space-2); vertical-align: middle; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.otpre-top { display: block; margin-top: var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otpre .ot-btn { margin-top: var(--ot-space-3); }
`;
