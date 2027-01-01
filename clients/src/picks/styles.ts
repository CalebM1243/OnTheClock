/** The Picks page's styles, over the shared site look. */
export const PICKS_CSS = `
.otn-weeks { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); margin-bottom: var(--ot-space-4); }
.otn-weeks h2 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); text-align: center; min-width: 0; }
.otn-weeks .ot-btn[aria-disabled="true"] { opacity: .5; cursor: default; }
.otn-record { margin-bottom: var(--ot-space-4); } .otn-record p { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-base); }
.otn-games { list-style: none; margin: 0; padding: 0; display: grid; gap: var(--ot-space-3); }
@media (min-width: 900px) { .otn-games { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.otn-game { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otn-when { display: flex; flex-wrap: wrap; justify-content: space-between; gap: var(--ot-space-2); margin: 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otn-how[data-how="Right"] { color: var(--ot-good); } .otn-how[data-how="Wrong"] { color: var(--ot-bad); }
.otn-sides { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-2); }
.otn-side { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); min-height: 64px; padding: var(--ot-space-2); text-align: left; border-radius: var(--ot-radius-md); border: 2px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); cursor: pointer; }
.otn-side[aria-pressed="true"] { border-color: var(--ot-accent); background: var(--ot-raised); }
.otn-side:disabled { cursor: default; border-color: var(--ot-line); } .otn-side[aria-pressed="true"]:disabled { border-color: var(--ot-accent); }
.otn-logo { width: 40px; height: 40px; flex: none; }
.otn-team { display: flex; flex-direction: column; min-width: 0; } .otn-team strong { font: 700 var(--ot-text-lg)/1.1 var(--ot-font-head); } .otn-team small { color: var(--ot-text-2); font-size: var(--ot-text-xs); }
.otn-sure { align-self: flex-start; min-height: 44px; padding: 0 var(--ot-space-2); border: 0; background: none; color: var(--ot-link); font-size: var(--ot-text-sm); cursor: pointer; }
.otn-sure:disabled { color: var(--ot-text-2); cursor: default; }
.otn-left { max-width: none; margin: var(--ot-space-4) 0 0; text-align: center; color: var(--ot-text-2); font-size: var(--ot-text-base); }
@media (forced-colors: active) { .otn-side[aria-pressed="true"] { border-color: Highlight; outline: 2px solid Highlight; } }
`;
