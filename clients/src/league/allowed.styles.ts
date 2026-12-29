import { CLUB_LINK_CSS } from "../site/ClubLink";
import { CLUB_LOGO_CSS } from "../teams/logo.styles";
import { SHADE_PERCENT } from "./allowed-shade";

const shade = (step: keyof typeof SHADE_PERCENT): string =>
  `.otl-allowed [data-step="${step}"] { background: color-mix(in srgb, var(--ot-accent) ${SHADE_PERCENT[step]}%, var(--ot-surface)); }`;

export const ALLOWED_CSS = `${CLUB_LOGO_CSS}${CLUB_LINK_CSS}
.otl-allowed .ot-seg { display: flex; align-self: stretch; }
.otl-allowed .ot-seg button { flex: 1 1 0; min-width: 0; padding: 0 var(--ot-space-2); }
.otl-allowed ol { list-style: none; margin: 0; padding: 0; }
.otl-allowed ol li { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: 0 var(--ot-space-2); padding: var(--ot-space-1) 0; border-bottom: 1px solid var(--ot-line); }
.otl-allowed li small { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-allowed .ot-club { color: inherit; text-decoration: none; }
.otl-allowed-club { display: inline-flex; align-items: center; gap: var(--ot-space-1); min-height: var(--ot-control); margin-block: calc(-1 * var(--ot-space-1)); color: inherit; font-weight: 700; text-decoration: none; }
.otl-allowed-club > span:last-child { text-decoration: underline; }
.otl-allowed .ont-logo { width: 24px; height: 24px; }
.otl-allowed .ont-logo img { width: 18px; height: 18px; }
.otl-allowed table { display: table; width: 100%; margin: 0; border-collapse: collapse; }
.otl-allowed caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-allowed th, .otl-allowed td { padding: var(--ot-space-1); border-bottom: 1px solid var(--ot-line); text-align: right; vertical-align: middle; font-variant-numeric: tabular-nums; white-space: nowrap; }
.otl-allowed th[scope="row"], .otl-allowed thead th:first-child { text-align: left; font-weight: 400; white-space: normal; }
.otl-allowed thead th { color: var(--ot-muted); }
.otl-allowed thead [aria-sort] { color: var(--ot-text); text-decoration: underline; text-underline-offset: 4px; }
.otl-allowed td small { color: var(--ot-muted); font-size: var(--ot-text-xs); }
/* On a shade the small words take the full text color: the quiet one is too faint there. */
.otl-allowed [data-step] small { color: var(--ot-text); }
.otl-allowed-mine { display: inline-flex; justify-content: flex-end; }
.otl-allowed-figure { padding: var(--ot-space-1); border-radius: var(--ot-radius-sm); text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.otl-allowed-figure small { margin-left: var(--ot-space-1); }
@media (max-width: 17em) { .otl-allowed-figure { white-space: normal; } }
${shade(2)}
${shade(3)}
${shade(4)}
.otl-allowed h3 { margin: 0; font-size: var(--ot-text-sm); }
.otl-allowed .otl-allowed-starters { list-style: none; margin: 0 0 var(--ot-space-3); padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(17em, 100%), 1fr)); gap: var(--ot-space-2); align-self: stretch; }
.otl-allowed-starters li { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-content: start; align-items: center; gap: var(--ot-space-1) var(--ot-space-2); padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-lg); background: var(--ot-tile); }
.otl-allowed-starters p { grid-column: 1 / -1; margin: 0; font-size: var(--ot-text-sm); }
.otl-allowed-starters p.otl-allowed-meets { grid-column: 2; }
.otl-allowed-bar { grid-column: 1 / -1; }
.otl-allowed-who { display: flex; align-items: center; gap: var(--ot-space-2); }
.otl-allowed-meets { display: flex; align-items: center; gap: var(--ot-space-1); }
.otl-allowed-starters .otl-allowed-club { margin-block: 0; }
.otl-allowed-bar { position: relative; display: block; height: 8px; border-radius: var(--ot-radius-sm); background: var(--ot-line); }
.otl-allowed-bar i { display: block; height: 100%; border-radius: var(--ot-radius-sm); background: var(--ot-meter); }
.otl-allowed-bar em { position: absolute; top: -3px; bottom: -3px; width: 2px; margin-left: -1px; background: var(--ot-text); }
@media (forced-colors: active) { .otl-allowed-bar { border: 1px solid CanvasText; } .otl-allowed-bar i, .otl-allowed-bar em { forced-color-adjust: none; background: CanvasText; } }
/* On a laptop the switch is the size of its words. */
@media (min-width: 900px) { .otl-allowed .ot-seg { display: inline-flex; align-self: flex-start; } .otl-allowed .ot-seg button { flex: 0 0 auto; min-width: 72px; min-height: 44px; padding: 0 var(--ot-space-4); } }
`;
