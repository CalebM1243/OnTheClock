/** Who is it? (/app/who-is-it/). */
export const WHOISIT_CSS = `
.otwi-line { font-size: var(--ot-text-lg); font-weight: 650; margin: var(--ot-space-2) 0; }
.otwi-note { color: var(--ot-muted); font-size: var(--ot-text-sm); margin: var(--ot-space-2) 0; }
.otwi-clues { margin: 0 0 var(--ot-space-3); padding-left: var(--ot-space-4); }
.otwi-bars { list-style: none; margin: var(--ot-space-2) 0; padding: 0; }
.otwi-bars li { display: grid; grid-template-columns: 3rem 1fr 3rem; align-items: center; gap: var(--ot-space-2); }
.otwi-bars i { display: block; height: 10px; min-width: 2px; border-radius: var(--ot-radius-sm); background: var(--ot-series-1); }
.otwi-guesses, .otwi-found { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.otwi-guess { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.otwi-squares { display: grid; grid-template-columns: repeat(auto-fit, minmax(8rem, 1fr)); gap: var(--ot-space-1); }
.otwi-square { border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-sm); padding: var(--ot-space-1) var(--ot-space-2); font-size: var(--ot-text-sm); }
.otwi-square[data-yes="true"] { background: var(--ot-accent); border-color: var(--ot-accent-edge); color: var(--ot-accent-ink); font-weight: 700; }
.otwi-form { margin-top: var(--ot-space-3); }
.otwi-form label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.otwi-found { margin-top: var(--ot-space-2); }
.ots-frame .otwi-found button { width: 100%; justify-content: space-between; white-space: normal; text-align: left; }
.otwi-found .otwi-note { margin: 0; white-space: nowrap; }
.otwi-who { display: flex; align-items: center; gap: var(--ot-space-3); margin: var(--ot-space-3) 0; }
.otwi-who a { display: inline-flex; align-items: center; min-height: 44px; font-size: var(--ot-text-lg); font-weight: 700; color: var(--ot-link); }
.otwi-tally b { font-size: var(--ot-text-lg); }
`;
