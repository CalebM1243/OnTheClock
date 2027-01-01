import { TWO_FROM } from "../site/wide";
import { PHONE } from "../ui/SiteNav";

/** The account page's own styles, over the shared site look and the stats page's. */
export const ACCOUNT_CSS = `
/* Two columns, each card as tall as what it holds: the person's own things on the left, what
   is kept and deleting it on the right. Not CSS columns: Safari carries the last card's margin
   and shadow over to the top of the second one. */
@media ${TWO_FROM} {
  /* The frame is as wide as every other page's (#1308); reading text stays narrow. In one
     column (a tablet held upright) the cards are as wide as the page. */
  .ots-frame > :not(.ots-header, .ot-sitefoot) { max-width: 760px; }
  .ots-frame > .ots-cards2.ots-cards2 { display: flow-root; max-width: none; }
  .ots-cards2 > * { margin-bottom: var(--ot-space-4); }
  .ots-cards2 > :not(.ota-slot ~ *) { float: left; clear: left; width: calc(50% - var(--ot-space-2)); }
  .ots-cards2 > .ota-slot ~ * { margin-left: calc(50% + var(--ot-space-2)); }
}
.ots-card p { color: var(--ot-text-2); }
/* The first grey card is as tall as "Your account", which takes its place. */
.ots-skel-card { min-height: 250px; }
@media (max-width: 520px) { .ots-skel-card { min-height: 355px; } }
.ota-facts { display: grid; grid-template-columns: minmax(120px, 16em) minmax(9em, 1fr); gap: var(--ot-space-2) var(--ot-space-4); margin: 0 0 var(--ot-space-3); }
/* A phone has no room for two columns: each value goes under its name. */
@media (max-width: 520px) { .ota-facts { grid-template-columns: minmax(0, 1fr); gap: 2px; } .ota-facts dd + dt { margin-top: var(--ot-space-3); } }
/* Counts stay beside their names at every width. */
.ota-facts.ota-counts { grid-template-columns: minmax(0, 1fr) auto; gap: var(--ot-space-2) var(--ot-space-4); }
.ota-counts dd { text-align: right; }
.ota-facts.ota-counts dd + dt { margin-top: 0; }
.ota-facts dt { color: var(--ot-muted); }
.ota-facts dd { margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.ots-card > .ot-btn + p { margin-top: var(--ot-space-3); }
.ota-signed { margin: 0 0 var(--ot-space-1); color: var(--ot-muted); }
.ots-card .ota-sessions { list-style: none; margin: 0 0 var(--ot-space-3); padding: 0; }
.ota-sessions li { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2) var(--ot-space-3); min-height: 52px; padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); }
.ota-session { display: flex; flex-direction: column; font-weight: 600; }
.ota-session small { color: var(--ot-muted); font-weight: 400; font-size: var(--ot-text-sm); }
.ota-ask { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.ots-card .ota-rows { list-style: none; margin: 0 0 var(--ot-space-3); padding: 0; }
.ota-rows li { border-top: 1px solid var(--ot-line); }
.ota-rows li:last-child { border-bottom: 1px solid var(--ot-line); }
.ota-rows a { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 52px; padding: var(--ot-space-2) 0; box-sizing: border-box; color: var(--ot-text); text-decoration: none; font-weight: 600; }
.ota-rows a span { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.ota-rows a small { color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 400; }
.ota-rows a svg { flex: none; color: var(--ot-muted); }
.ota-rows a:hover span { text-decoration: underline; }
.ota-yahoo-go { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.ota-slot:empty { display: none; }
.ota-alerts { scroll-margin-top: var(--ot-space-3); }
.ota-alerts h3 { margin: var(--ot-space-4) 0 var(--ot-space-2); font-size: var(--ot-text-sm); font-weight: 650; color: var(--ot-text-2); }
.ota-switch label { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; font-weight: 500; }
.ota-switch input { width: 22px; height: 22px; flex: none; accent-color: var(--ot-accent-mark); }
.ota-switch input[aria-disabled="true"] { cursor: not-allowed; opacity: 0.6; }
.ota-switch span { min-width: 0; overflow-wrap: anywhere; }
.ota-score-choices { padding-left: calc(22px + var(--ot-space-3)); }
.ots-card .ota-switch p { margin: -4px 0 var(--ot-space-2); padding-left: calc(22px + var(--ot-space-3)); color: var(--ot-muted); font-size: var(--ot-text-base); }
.ots-card .ota-alert-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-3); margin: var(--ot-space-3) 0 0; }
.ota-alert-actions:empty { display: none; }
.ota-alerts .ot-btn[aria-disabled="true"] { opacity: 0.6; cursor: not-allowed; }
.ota-alerts .otl-steps { padding-left: 1.4rem; }
.ota-alerts .otl-more summary { min-height: 44px; display: flex; align-items: center; color: var(--ot-muted); }
.ota-message-list { list-style: none; margin: 0 0 var(--ot-space-3); padding: 0; }
.ota-message-list li { border-top: 1px solid var(--ot-line); padding: var(--ot-space-3) 0; }
.ota-message { display: flex; flex-direction: column; gap: 2px; color: var(--ot-text); text-decoration: none; overflow-wrap: anywhere; }
.ota-message small, .ota-message-list li > small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ota-message-body { white-space: pre-line; color: var(--ot-text-2); }
a.ota-message strong { text-decoration: underline; text-underline-offset: 3px; }
.ota-message-list li[data-past] .ota-message, .ota-message-list li[data-past] .ota-message span { color: var(--ot-muted); }
.ots-card .ota-message-list p.ota-undelivered { margin: var(--ot-space-2) 0 0; color: var(--ot-bad); }
.ota-news { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 56px; box-sizing: border-box; margin-bottom: var(--ot-space-3); color: var(--ot-text); text-decoration: none; }
.ota-news span:nth-child(2) { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.ota-news small { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
/* The color switch: on a phone it lives here, on a computer in the header and footer. */
.ota-colors { display: none; }
.ota-colors .ot-theme-label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
@media ${PHONE} { .ota-colors { display: block; } }
.ota-fold { margin-top: var(--ot-space-3); }
.ota-fold summary { cursor: pointer; min-height: var(--ot-control); display: flex; align-items: center; font-weight: 600; }
.ota-fold .ota-fold { margin-left: var(--ot-space-3); }
.ota-danger { border-color: var(--ot-bad-line); }
.ota-form { padding: 0; margin: 0; max-width: none; }
.ota-form .ota-delete { background: var(--ot-bad); color: var(--ot-bad-ink); }
.ota-form .ota-delete:disabled { background: var(--ot-raised); color: var(--ot-muted); border: 1px solid var(--ot-line); cursor: not-allowed; }
.ots-meaning a { padding: var(--ot-space-3) 0; }
`;
