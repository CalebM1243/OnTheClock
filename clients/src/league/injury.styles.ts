/** The Injury luck page's own styles (the rows and cards come from the shared ones). */
import { WIDE_FROM } from "../site/wide";

export const INJURY_CSS = `
.otij-big { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-big); line-height: .9; font-variant-numeric: tabular-nums; }
@media ${WIDE_FROM} { .otij-big { font-size: var(--ot-text-giant); } }
.otij-said { margin: var(--ot-space-2) 0 var(--ot-space-4); font-size: var(--ot-text-lg); }
.otij-when, .otij-few { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otij-teams { list-style: none; margin: 0; padding: 0; }
.otij-teams > li { border-bottom: 1px solid var(--ot-line); }
.otij-teams > li:last-child { border-bottom: 0; }
.otij-team.otij-team { display: flex; align-items: center; gap: var(--ot-space-2); width: 100%; min-height: 56px; padding: var(--ot-space-2) 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.otij-bar { display: block; height: 8px; margin-top: var(--ot-space-1); }
.otij-bar > span { display: block; height: 100%; min-width: 2px; border-radius: var(--ot-radius-sm); background: var(--ot-loss); }
.otij-open { padding: 0 0 var(--ot-space-3) var(--ot-space-4); }
.otij-worst { display: flex; align-items: center; gap: var(--ot-space-3); margin: 0; }
.otij-fine { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otij-fine a { display: inline-block; min-width: 40px; padding: var(--ot-space-3) 0; }
`;
