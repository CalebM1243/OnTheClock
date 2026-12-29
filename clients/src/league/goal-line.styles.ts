/** The ring and the dot on a picture (issue #2874), the same wherever one is shown. */
export const GOAL_CSS = `
[data-drive="near"] .op-pic { border-radius: 50%; outline: 3px solid var(--ot-accent-mark); outline-offset: 2px; }
[data-drive="near"][data-theirs] .op-pic { outline-color: var(--ot-muted); }
[data-drive="ball"] .op-pic::after { content: ""; position: absolute; top: -2px; left: -2px; width: 8px; height: 8px; border-radius: 50%; background: var(--ot-accent-mark); box-shadow: 0 0 0 2px var(--ot-surface); }
[data-drive="ball"][data-theirs] .op-pic::after { background: var(--ot-muted); }
@media (prefers-reduced-motion: no-preference) {
  [data-drive="near"] .op-pic { animation: otl-near-glow 1.6s ease-out 1; }
}
@keyframes otl-near-glow { from { box-shadow: 0 0 0 0 var(--ot-accent-mark); } 40% { box-shadow: 0 0 12px 6px var(--ot-accent-mark); } to { box-shadow: 0 0 0 0 transparent; } }
.otl-face-when[data-near], .otvs-near, .otl-near { color: var(--ot-accent-text); font-weight: 700; }
[data-theirs] .otvs-near { color: var(--ot-muted); }
/* The words wrap: beside a position tag they would run into the other side on a phone. */
.otvs-meta:has(.otvs-near) { white-space: normal; }
.ots-card .otl-near { margin: 0; min-height: 1.4em; font-size: var(--ot-text-sm); line-height: 1.4; }
`;
