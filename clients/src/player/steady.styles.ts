/** The strips of "Good weeks" (`Steady.tsx`): no colors beyond the text's own. */
export const STEADY_CSS = `
.otv .otv-steady h3 { margin: 0 0 var(--ot-space-2); font-family: var(--ot-font-head); font-size: var(--ot-text-lg); }
.otv .otv-steady-strip { margin: 0; }
.otv-steady-strip figcaption { margin-top: var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.otv-steady-line { position: relative; margin: 0 4px; border-bottom: 1px solid var(--ot-line-strong); }
.otv-steady-dot { position: absolute; width: 8px; height: 8px; margin-left: -4px; border-radius: 50%; background: var(--ot-text); }
.otv-steady-middle { position: absolute; top: 0; bottom: -5px; width: 2px; margin-left: -1px; background: var(--ot-muted); }
.otv .otv-steady-ends { display: flex; justify-content: space-between; margin: var(--ot-space-1) 0 0; color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otv .otv-steady-words { margin: var(--ot-space-2) 0 0; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
`;
