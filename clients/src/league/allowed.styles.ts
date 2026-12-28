import { CLUB_LINK_CSS } from "../site/ClubLink";

export const ALLOWED_CSS = `${CLUB_LINK_CSS}
.otl-allowed .ot-seg { display: flex; align-self: stretch; }
.otl-allowed .ot-seg button { flex: 1 1 0; min-width: 0; padding: 0 var(--ot-space-2); }
.otl-allowed ol { list-style: none; margin: 0; padding: 0; }
.otl-allowed li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0 var(--ot-space-2); padding: var(--ot-space-1) 0; border-bottom: 1px solid var(--ot-line); }
.otl-allowed li small { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-allowed li a { display: inline-flex; align-items: center; min-height: var(--ot-control); margin-block: calc(-1 * var(--ot-space-1)); color: inherit; font-weight: 700; }
.otl-allowed-mine { grid-column: 1 / -1; font-size: var(--ot-text-sm); }
.otl-allowed-figure { align-self: center; text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.otl-allowed-figure small { margin-left: var(--ot-space-1); }
@media (max-width: 17em) { .otl-allowed-figure { white-space: normal; } }
`;
