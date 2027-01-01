/** The "how long is he out" page's styles, over the stats page's frame and cards. */
export const TIMEOUT_CSS = `
#app { height: auto; display: block; }
.ots-card h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-lg); line-height: 1.25; }
.ots-headline { margin: 0; font-size: var(--ot-text-md); line-height: 1.4; font-weight: 600; }
.ots-head-sub { margin: var(--ot-space-2) 0 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otto-pickers { display: flex; flex-direction: column; gap: var(--ot-space-3); }
.otto-pickers label { display: flex; flex-direction: column; gap: var(--ot-space-1); font-size: var(--ot-text-sm); font-weight: 600; min-width: 0; }
.otto-pickers select { box-sizing: border-box; width: 100%; min-height: 44px; padding: 0 var(--ot-space-2); border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: transparent; color: var(--ot-text); font: inherit; font-size: var(--ot-text-md); font-weight: 400; }
.otto-yours { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); list-style: none; margin: 0; padding: 0; }
.otto-curve { width: 100%; margin-top: var(--ot-space-3); border-collapse: collapse; font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otto-curve th { text-align: left; font-weight: 600; padding: var(--ot-space-1) var(--ot-space-2) var(--ot-space-1) 0; }
.otto-curve th[scope="row"] { width: 3em; color: var(--ot-muted); }
.otto-curve td { width: 100%; padding: var(--ot-space-1) 0; }
.otto-cell { display: flex; align-items: center; gap: var(--ot-space-2); }
.otto-bar { flex: 1 1 0; height: 10px; border-radius: var(--ot-radius-sm); background: var(--ot-line); overflow: hidden; }
.otto-bar span { display: block; height: 100%; background: var(--ot-gain); }
@media (forced-colors: active) { .otto-bar { border: 1px solid CanvasText; } .otto-bar span { forced-color-adjust: none; background: CanvasText; } }
.otto-share { min-width: 3em; text-align: right; }
.otto-found { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--ot-space-3); align-items: start; }
/* A laptop holds everyone, the reserve and the rest next to each other. */
@media (min-width: 900px) { .otto-found { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
.otto-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
`;
