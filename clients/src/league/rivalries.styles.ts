/** The Rivalries tab's own styles (the rows and cards come from the shared ones). */
import { WIDE_FROM } from "../site/wide";

export const RIVALRIES_CSS = `
/* Nobody picked yet: the two game lists sit side by side, not alone in the second column. */
@media (min-width: 900px) { [data-unpicked] > .otl-col { grid-column: 1 / -1; display: grid; grid-template-columns: 1fr 1fr; gap: var(--ot-space-4); } [data-unpicked] > [aria-labelledby="otv-all-title"] { display: none; } }
.otv-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2) var(--ot-space-4); margin-bottom: var(--ot-space-4); }
.ots-card .otv-top h2 { margin: 0; }
.otv-pickteam.otv-pickteam { flex-flow: row wrap; align-items: center; gap: var(--ot-space-1) var(--ot-space-2); min-width: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otv-pickteam select { width: auto; max-width: min(100%, 15em); }
.ots-card .otv-all { display: flex; flex-wrap: wrap; align-items: end; gap: var(--ot-space-2) var(--ot-space-4); margin: 0 0 var(--ot-space-4); }
.otv-all > strong { font-family: var(--ot-font-head); font-size: min(var(--ot-text-big), 16vw); line-height: .9; white-space: nowrap; font-variant-numeric: tabular-nums; }
.otv-all-words { flex: 1 1 10em; max-width: 360px; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otv-all .otl-meter { margin: 0 0 var(--ot-space-2); }
.otv-all ~ .otl-halves { padding-top: var(--ot-space-4); border-top: 1px solid var(--ot-line); }
.otl-teams > li.otv-item { flex-wrap: wrap; }
.otl-teams > li.otv-item > .otv-open { display: flex; flex: 1 1 0; align-items: center; gap: var(--ot-space-3); min-width: 0; min-height: 44px; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.otl-teams > li.otv-item > .otv-open { flex-wrap: wrap; }
.otv-open > .otl-team-words { flex: 1 1 9em; }
.otv-open > .otl-team-right { margin-left: auto; }
.otl-teams > li.otv-item > .otv-one { flex: 1 1 100%; min-width: 0; padding-top: var(--ot-space-3); }
.otv-one .otv-series { display: flex; align-items: center; justify-content: center; gap: var(--ot-space-4); margin: 0 0 var(--ot-space-2); }
.otv-series > strong { font-family: var(--ot-font-head); font-size: var(--ot-text-big); line-height: 1; font-variant-numeric: tabular-nums; }
.otv-series-words { text-align: center; }
@media ${WIDE_FROM} { .otv-all > strong { font-size: var(--ot-text-giant); } }
`;
