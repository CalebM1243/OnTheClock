/** The dynasty trade page's styles, over the stats page's frame and cards. */
export const DYNASTY_CSS = `
#app { height: auto; display: block; }
.ots-card h2 { margin: 0 0 10px; font-size: 20px; line-height: 1.25; }
.ots-card h3 { margin: 0 0 8px; font-size: 16px; }
.otdy-formats { display: flex; gap: 8px; }
.otdy-formats button { min-height: 44px; padding: 0 18px; border-radius: 22px; border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text-2); font: inherit; font-weight: 600; cursor: pointer; }
.otdy-formats button[aria-pressed="true"] { background: var(--ot-accent); border-color: var(--ot-accent); color: var(--ot-accent-ink); }
.otdy-sides { display: grid; grid-template-columns: 1fr; gap: 14px; }
@media (min-width: 760px) { .otdy-sides { grid-template-columns: 1fr 1fr; } }
.otdy-side { background: var(--ot-inset); border: 1px solid var(--ot-line); border-radius: 12px; padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.otdy-items { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.otdy-items li { display: grid; grid-template-columns: 1fr auto auto; align-items: center; gap: 10px; }
.otdy-items strong, .otdy-found strong { color: var(--ot-accent); font-variant-numeric: tabular-nums; }
.otdy-items small, .otdy-found small { color: var(--ot-muted); }
.otdy-items button { min-width: 44px; min-height: 44px; border-radius: 8px; border: 1px solid var(--ot-line); background: transparent; color: var(--ot-text-2); font: inherit; cursor: pointer; }
.otdy-search label, .otdy-pick label, .otdy-filters label { display: flex; flex-direction: column; gap: 4px; font-size: 14px; color: var(--ot-text-2); }
.otdy-search input, .otdy-pick select, .otdy-filters input, .otdy-filters select { min-height: 44px; padding: 0 10px; border-radius: 10px; border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text); font: inherit; }
.otdy-found { list-style: none; margin: 6px 0 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.otdy-found button { width: 100%; min-height: 40px; text-align: left; padding: 0 10px; border-radius: 8px; border: 1px solid var(--ot-line); background: var(--ot-surface); color: var(--ot-text); font: inherit; cursor: pointer; }
.otdy-pick { display: grid; grid-template-columns: repeat(3, 1fr) auto; gap: 8px; align-items: end; }
@media (max-width: 520px) { .otdy-pick { grid-template-columns: 1fr 1fr; } }
.otdy-pick button, .otdy-check { min-height: 44px; padding: 0 16px; border-radius: 10px; border: 0; background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otdy-check { margin-top: 14px; }
.otdy-pick button:disabled, .otdy-check:disabled { opacity: .5; cursor: not-allowed; }
.otdy-verdict { margin-top: 14px; padding: 14px 16px; border-radius: 12px; background: var(--ot-accent-bg); border: 1px solid var(--ot-accent-line); }
.otdy-headline { margin: 0 0 6px; font-size: 18px; font-weight: 700; }
.otdy-filters { display: grid; grid-template-columns: 1fr auto; gap: 8px; }
.otdy-formats button:focus-visible, .otdy-items button:focus-visible, .otdy-found button:focus-visible, .otdy-pick button:focus-visible, .otdy-check:focus-visible, .otdy-search input:focus-visible, .otdy-pick select:focus-visible, .otdy-filters input:focus-visible, .otdy-filters select:focus-visible, .ots-card table:focus-visible { outline: 2px solid var(--ot-link); outline-offset: 2px; }
`;
