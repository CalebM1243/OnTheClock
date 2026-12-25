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
  .ots-frame > .ots-cards2.ots-cards2 { display: flow-root; max-width: 1180px; }
  .ots-cards2 > * { margin-bottom: var(--ot-space-4); }
  .ots-cards2 > :not(.ota-slot ~ *) { float: left; clear: left; width: calc(50% - var(--ot-space-2)); }
  .ots-cards2 > .ota-slot ~ * { margin-left: calc(50% + var(--ot-space-2)); }
}
.ots-card p { color: var(--ot-text-2); }
.ota-facts { display: grid; grid-template-columns: minmax(120px, 16em) minmax(9em, 1fr); gap: var(--ot-space-2) var(--ot-space-4); margin: 0 0 var(--ot-space-3); }
/* A phone has no room for two columns: each value goes under its name. */
@media (max-width: 520px) { .ota-facts { grid-template-columns: minmax(0, 1fr); gap: 2px; } .ota-facts dd + dt { margin-top: var(--ot-space-3); } }
/* Counts stay beside their names at every width. */
.ota-facts.ota-counts { grid-template-columns: minmax(0, 1fr) auto; gap: var(--ot-space-2) var(--ot-space-4); }
.ota-counts dd { text-align: right; }
.ota-facts.ota-counts dd + dt { margin-top: 0; }
.ota-facts dt { color: var(--ot-muted); }
.ota-facts dd { margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.ota-facts dd a { display: inline-block; padding: 3px 0; }
@media (pointer: coarse) { .ota-facts dd a { padding: 12px 0; margin: -9px 0; } }
.ots-card > .ot-btn + p { margin-top: var(--ot-space-3); }
.ots-card .ota-more { display: flex; flex-wrap: wrap; gap: 0 var(--ot-space-6); margin: 0 0 var(--ot-space-2); }
.ota-more a { display: inline-flex; align-items: center; min-height: 44px; }
.ota-slot:empty { display: none; }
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
