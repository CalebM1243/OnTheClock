/** The NFL playoff bracket page. */
export const BRACKET_CSS = `
/* The four rounds share one line; on the narrowest phones, two and two. */
/* The rounds share a line, and take another when large text needs it. */
.ot-seg.nb-seg { display: flex; }
.ot-seg.nb-seg button { flex: 1 0 auto; min-width: min-content; padding-inline: var(--ot-space-1); white-space: nowrap; }
.nb-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.nb-bracket { display: grid; gap: var(--ot-space-3); }
.nb-col ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; justify-content: space-around; gap: var(--ot-space-2); }
.nb-col h2 { margin: 0 0 var(--ot-space-2); font-size: var(--ot-text-sm); }
.nb-col:not([data-shown]) { display: none; }
.nb-game { position: relative; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); min-width: 0; }
.nb-unknown { padding: var(--ot-space-3) var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-sm); border-style: dashed; }
.ots-frame .nb-face { display: flex; flex-direction: column; align-items: stretch; gap: 2px; width: 100%; min-height: 44px; margin: 0; padding: var(--ot-space-2); box-sizing: border-box; background: none; border: 0; border-radius: var(--ot-radius-md); color: inherit; font: inherit; text-align: left; box-shadow: none; }
.ots-frame button.nb-face { cursor: pointer; }
.nb-side { display: flex; align-items: center; gap: var(--ot-space-2); }
.nb-side[data-lost] strong, .nb-side[data-lost] .nb-score { color: var(--ot-muted); font-weight: 400; }
.nb-logo, .nb-nologo { width: 20px; height: 20px; flex: none; }
.nb-score { margin-left: auto; font-variant-numeric: tabular-nums; font-weight: 700; }
.nb-under { display: block; margin: 0; color: var(--ot-muted); font-size: var(--ot-text-xs); overflow-wrap: anywhere; }
.nb-yours { color: var(--ot-text); }
.nb-players { border-top: 1px solid var(--ot-line); padding: 0 var(--ot-space-2); }
.nb-players ul { gap: 0; }
.nb-players li { display: flex; align-items: center; gap: var(--ot-space-2); padding: 4px 0; }
.nb-who { flex: 1; min-width: 0; font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
.nb-points { font-variant-numeric: tabular-nums; font-size: var(--ot-text-sm); }
.nb-others { font-size: var(--ot-text-xs); overflow-wrap: anywhere; }
.nb-pool { display: flex; align-items: center; min-height: 44px; }
.nb-champion { font-size: var(--ot-text-lg); margin: 0; }
@media (min-width: 1000px) {
  .nb-seg { display: none; }
  .nb-bracket { grid-template-columns: repeat(7, minmax(0, 1fr)); gap: var(--ot-space-2); }
  .nb-col, .nb-col:not([data-shown]) { display: flex; flex-direction: column; }
  .nb-col ul { flex: 1; }
  .nb-players li .op-pic { display: none; }
}
`;
