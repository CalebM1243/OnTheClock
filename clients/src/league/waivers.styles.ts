import { WIDE_FROM } from "../site/wide";
import { ALERTS_CSS } from "./NewsAlerts";

/** The Waivers tab's own styles. */
export const WAIVERS_CSS = `${ALERTS_CSS}
/* The first claim on Waivers, large: his face, then what he adds, then who makes way. */
.otl-row[data-lead] { gap: var(--ot-space-3); padding-bottom: var(--ot-space-4); }
.otl-row[data-lead] > .otl-job-main { display: contents; }
.otl-row[data-lead] .otl-half { flex: 1 0 100%; }
.otl-row[data-lead] .otl-half:not(.otl-half-out) .op-pic { --d: 64px; }
.otl-row[data-lead] .otl-job-title { font-family: var(--ot-font-head); font-size: var(--ot-text-xl); line-height: 1.1; }
.otl-row[data-lead] > .otl-job-right { order: 1; flex: 1 0 100%; max-width: none; flex-flow: row wrap; align-items: baseline; gap: 0 var(--ot-space-3); text-align: left; }
.otl-row[data-lead] .otl-job-pts { font-size: var(--ot-text-title); line-height: 1; }
.otl-row[data-lead] .otl-half-out { order: 2; }
.otl-row[data-lead] > :is(.otl-job-tags, .otl-job-bys) { order: 3; padding-left: 0; }
.otl-row[data-lead] > .otl-donebar { order: 4; }
.otl-row[data-lead] > .otl-drops-box { order: 5; flex: 1 0 100%; }
.otl-row[data-lead] .otl-job-detail { padding-right: 0; }
@container (min-width: 480px) {
  .otl-row[data-lead] .otl-half:not(.otl-half-out) { flex: 1 1 0; }
  .otl-row[data-lead] > .otl-job-right { flex: none; flex-direction: column; align-items: flex-end; text-align: right; }
}
@media ${WIDE_FROM} { .otl-row[data-lead] .otl-job-pts { font-size: var(--ot-text-display); } }
`;
