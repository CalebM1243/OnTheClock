/** The try-a-draft page's own layout; colours and pieces come from the shared look. */
export const TRY_CSS = `
.try-frame { max-width: 560px; }
.try-brand { display: inline-flex; align-items: center; gap: 8px; min-height: var(--ot-control); font-weight: 700; font-size: var(--ot-text-lg); color: var(--ot-text); text-decoration: none; }
.try-brand svg { color: var(--ot-accent-text); }
.try-clock h2 { margin: 2px 0 0; font-size: var(--ot-text-lg); }
.try-clock p, .try-line { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.try-ours .op-cell { display: flex; }
.try-ours ul { margin: var(--ot-space-2) 0 var(--ot-space-3); padding-left: 18px; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.try-head { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); }
.try-odds { text-align: right; font-weight: 700; flex: none; }
.try-odds small { display: block; font-weight: 400; color: var(--ot-muted); }
.try-wide { display: flex; width: 100%; }
.try-other { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); width: 100%; text-align: left; padding-block: var(--ot-space-2); }
.try-others, .try-list { display: flex; flex-direction: column; gap: var(--ot-space-2); margin: 0; padding: 0; list-style: none; }
.try-team { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.try-team > span { display: inline-flex; align-items: center; }
.try-two { display: grid; grid-template-columns: 1fr 1fr; gap: var(--ot-space-3); }
.try-two p { margin: 0; }
.try-grade { display: block; font-size: var(--ot-text-display); font-weight: 800; line-height: 1.1; letter-spacing: -.03em; }
.try-row { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); border-top: 1px solid var(--ot-line); padding-top: var(--ot-space-2); }
.try-row > span:last-child { color: var(--ot-muted); font-size: var(--ot-text-sm); text-align: right; flex: none; }
.try-intro h2 { margin: var(--ot-space-3) 0 var(--ot-space-2); font-size: var(--ot-text-title); }
.try-lead { margin: 0; font-size: var(--ot-text-md); font-weight: 700; }
.try-intro ul { margin: var(--ot-space-3) 0; padding-left: 18px; color: var(--ot-text-2); }
.try-intro a { display: inline-flex; align-items: center; min-height: 44px; }
/* With scripts the first board replaces the words: shown only if it is slow to come, so a
   fast phone never sees them flash, and tall enough that the footer doesn't jump. */
@media (scripting: enabled) {
  .try-intro { min-height: 100vh; animation: try-late 0s 1s both; }
}
@keyframes try-late { from { visibility: hidden; } }
.try-actions { display: flex; flex-direction: column; gap: var(--ot-space-2); align-items: stretch; text-align: center; }
`;
