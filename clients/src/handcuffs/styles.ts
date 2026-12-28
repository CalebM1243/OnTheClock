/** The handcuffs page's own styles, on top of the stats page's (`stats/styles.ts`). */
export const HANDCUFFS_CSS = `
.oth-lead { background: linear-gradient(100deg, var(--ot-accent-bg), var(--ot-surface) 55%); }
.ots-card.oth-lead, .ots-card.oth-card, .ots-card.oth-fold { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.ots-card.oth-fold:not([open]) { gap: 0; }
/* Where "Your running backs" will be, for someone who has been here before (theme-init.js
   marks them): without it the whole page moves down when the card arrives. */
.oth-yours-room { display: none; }
:root[data-known] .oth-yours-room { display: block; min-height: 19rem; }
.ots-page .oth-lead h2, .ots-page .oth-card h2 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.oth-lead p, .oth-card p, .oth-fold p { margin: 0; }
.oth-figures { display: flex; flex-wrap: wrap; gap: var(--ot-space-3) var(--ot-space-4); }
.oth-figure { flex: 1 1 96px; display: flex; flex-direction: column; }
.oth-figure b { font: 700 var(--ot-text-xl)/1.1 var(--ot-font-head); color: var(--ot-text); font-variant-numeric: tabular-nums; }
.oth-figure span, .oth-small, .oth-date, .oth-team, .oth-backup { color: var(--ot-muted); font-size: var(--ot-text-sm); }
@media (min-width: 760px) { .oth-figures { column-gap: 48px; } .oth-figures .oth-figure { flex: 0 1 auto; } }
.oth-find { min-height: 72px; }
.oth-find label { display: block; }
.oth-find label > span { display: block; margin-bottom: var(--ot-space-1); line-height: 20px; }
:is(#app, .ots-frame) .oth-find input[type="search"] { display: block; width: 100%; margin: 0; }
.oth-list { list-style: none; margin: 0; padding: 0; }
.oth-list.oth-hits { margin: var(--ot-space-3) 0 0; padding: 0 var(--ot-space-4); }
.oth-nomatch { margin: var(--ot-space-3) 0 0; }
.oth-row { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 60px; padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.oth-row:first-child { border-top: 0; }
.oth-list .op-disc:not(.op-disc-logo) { background: var(--ot-raised); color: var(--ot-text); }
.oth-list img { position: relative; }
.oth-list img::before { content: var(--letters); position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; background: var(--logo-plate); color: var(--ot-accent-ink); font-size: var(--ot-text-xs); font-style: normal; }
.oth-who { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.oth-list.oth-mine-list { display: flex; flex-direction: column; }
.oth-mine { display: flex; align-items: flex-start; gap: var(--ot-space-3); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); overflow-wrap: anywhere; }
.oth-mine:first-child { border-top: 0; }
.oth-mine-words { display: flex; flex-direction: column; min-width: 0; }
.oth-mine-words > span, .oth-who-has { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.oth-who-has { font-weight: 600; }
.oth-mine a { display: inline-flex; align-self: flex-start; align-items: center; min-height: 44px; }
.oth-fold > summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; font-weight: 600; }
.oth-fold a { display: inline-flex; align-items: center; min-height: 44px; }
@media (min-width: 760px) { .oth-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-4); } .oth-row:nth-child(-n+2) { border-top: 0; } }
@media (min-width: 1000px) { .oth-list { grid-template-columns: repeat(3, minmax(0, 1fr)); } .oth-row:nth-child(-n+3) { border-top: 0; } }
`;
