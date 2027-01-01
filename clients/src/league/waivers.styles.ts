import { WIDE_FROM } from "../site/wide";
import { UPRIGHT } from "../ui/SiteNav";
import { CALM_CSS } from "./calm";
import { ALERTS_CSS } from "./NewsAlerts";

/** The Waivers tab's own styles. */
export const WAIVERS_CSS = `${ALERTS_CSS}
${CALM_CSS}
/* The moves card with nothing to claim: the calm row, its tags under the words. */
.ots-card .otl-calm .otl-calm-words { max-width: none; font-size: var(--ot-text-sm); font-weight: 650; }
.otl-calm-words > .otl-heading-tags { display: inline; float: none; margin: 0; }
.otl-calm-words .otl-money-tag { display: inline-block; margin: -8px 0; padding: 8px 0; vertical-align: baseline; }
/* Money left and the age together would break the title in two on a phone: their own line. */
@media ${UPRIGHT} { section[aria-labelledby="otl-moves-title"] > .otl-heading-tags:has(> * + *) { float: none; justify-content: flex-start; margin: 0 0 var(--ot-space-1); } }
/* A player to move out of IR comes before every claim: its own strip, clear of the one below. */
.otl-irnote { margin: var(--ot-space-2) 0 var(--ot-space-3); padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-md); background: var(--ot-inset); }
.otl-irnote > .otl-ir { margin: 0; }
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
/* The tick stands on the line of the tags, at its end: as tall there as its circle, its tap
   area reaching over that evenly. */
.otl-row[data-lead] > .otl-donebar { order: 4; flex: none; align-self: center; width: 28px; height: 28px; margin-left: auto; }
.ots-frame .otl-row[data-lead] > .otl-donebar .otl-done { bottom: -8px; }
/* "Drop someone else" stands on the line of the tags and the tick where there is room, so
   the first move is no taller for it; its list opens under the whole card. */
.otl-row[data-lead] > .otl-drops-box { display: contents; }
.otl-row[data-lead]:has(> .otl-drops-box) { padding-bottom: var(--ot-space-1); }
.otl-row[data-lead]:has(> .otl-donebar) > .otl-job-tags { flex: 1 1 auto; padding-right: 0; }
.otl-row[data-lead] > .otl-drops-box > .otl-drops-open { order: 3; align-self: center; }
.otl-row[data-lead] > .otl-drops-box > div { order: 5; flex: 1 0 100%; }
.otl-row[data-lead] .otl-job-detail { padding-right: 0; }
@container (min-width: 480px) {
  .otl-row[data-lead] .otl-half:not(.otl-half-out) { flex: 1 1 0; }
  .otl-row[data-lead] > .otl-job-right { flex: none; flex-direction: column; align-items: flex-end; text-align: right; }
}
@media ${WIDE_FROM} { .otl-row[data-lead] .otl-job-pts { font-size: var(--ot-text-display); } }
.otl-myclaims { margin: var(--ot-space-3) 0 0; }
/* With nothing to claim it shares the sentence's row, so the free players stay on the first screen. */
.otl-calm .otl-myclaims { flex: none; margin: 0 0 0 auto; }
.otl-calm .otl-myclaims button { min-height: 44px; padding: 0 var(--ot-space-2); font-size: var(--ot-text-sm); }
.otl-calm:has(.otl-myclaims) { margin-block: calc(-1 * var(--ot-space-1)); }
.ots-card .otl-calm:has(.otl-myclaims) .otl-calm-words { line-height: 1.25; }
.otl-bench-free { display: flex; align-items: center; column-gap: 0.25em; flex-basis: 100%; min-height: 44px; width: fit-content; position: relative; z-index: 1; padding: 0; border: 0; background: transparent; color: var(--ot-muted); font: inherit; font-size: var(--ot-text-sm); }
a.otl-bench-free, button.otl-bench-free { text-decoration: underline; cursor: pointer; }
.otl-bench-free b { color: var(--ot-text); font-variant-numeric: tabular-nums; }
.otl-bench-free b[data-better] { color: var(--ot-good); }
`;
