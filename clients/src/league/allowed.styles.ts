import { CLUB_LINK_CSS } from "../site/ClubLink";
import { CLUB_LOGO_CSS } from "../teams/logo.styles";

export const ALLOWED_CSS = `${CLUB_LOGO_CSS}${CLUB_LINK_CSS}
.otl-allowed .ot-seg { display: flex; align-self: stretch; }
.otl-allowed .ot-seg button { flex: 1 1 0; min-width: 0; padding: 0 var(--ot-space-2); }
.otl-allowed ol { list-style: none; margin: 0; padding: 0; }
.otl-allowed li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0 var(--ot-space-2); padding: var(--ot-space-1) 0; border-bottom: 1px solid var(--ot-line); }
.otl-allowed li small { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-allowed .ot-club { color: inherit; text-decoration: none; }
.otl-allowed-club { display: inline-flex; align-items: center; gap: var(--ot-space-1); min-height: var(--ot-control); margin-block: calc(-1 * var(--ot-space-1)); color: inherit; font-weight: 700; text-decoration: none; }
.otl-allowed-club > span:last-child { text-decoration: underline; }
.otl-allowed .ont-logo { width: 24px; height: 24px; }
.otl-allowed .ont-logo img { width: 18px; height: 18px; }
.otl-allowed table { display: table; width: 100%; max-width: 52em; margin: 0; border-collapse: collapse; }
.otl-allowed caption { text-align: left; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-allowed th, .otl-allowed td { padding: var(--ot-space-1); border-bottom: 1px solid var(--ot-line); text-align: right; vertical-align: middle; font-variant-numeric: tabular-nums; white-space: nowrap; }
.otl-allowed th[scope="row"], .otl-allowed thead th:first-child { text-align: left; font-weight: 400; white-space: normal; }
.otl-allowed th .otl-allowed-mine { display: block; }
.otl-allowed thead th { color: var(--ot-muted); }
.otl-allowed thead [aria-sort] { color: var(--ot-text); text-decoration: underline; text-underline-offset: 4px; }
.otl-allowed td[data-sorted] { background: var(--ot-raised); }
.otl-allowed td small { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-allowed-mine { grid-column: 1 / -1; font-size: var(--ot-text-sm); }
.otl-allowed-figure { align-self: center; text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.otl-allowed-figure small { margin-left: var(--ot-space-1); }
@media (max-width: 17em) { .otl-allowed-figure { white-space: normal; } }
`;
