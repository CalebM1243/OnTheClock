import { ALL_MEETS_CSS, MEETS_CSS } from "./meets.styles";
import { PHONE } from "./styles";

/** "All players" (AllPlayers.tsx): the filters and a table that fits a phone with name,
 * points and per game; the rest from 600 px. */
export const PLAYERS_CSS = `${MEETS_CSS}${ALL_MEETS_CSS}
.otl-all-card { display: flex; flex-direction: column; gap: var(--ot-space-3); container-type: inline-size; --all-bar: 0px; --all-top: 0px; }
/* The choices and the column heads stay on top while the list scrolls. --all-bar is the
 * choices' height, set by AllPlayers.tsx. */
.otl-all-bar { position: sticky; top: var(--all-top); z-index: 3; display: flex; flex-direction: column; gap: var(--ot-space-2); margin: calc(-1 * var(--ot-space-2)) 0 calc(-1 * var(--ot-space-3)); padding: var(--ot-space-2) 0; background: var(--ot-surface); }
.otl-all-views { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); }
:is(#app, .ots-frame) .otl-all-bar select { flex: 1 1 auto; width: auto; min-width: 0; min-height: 44px; padding-left: 10px; padding-right: 26px; background-position: right 14px center, right 8px center; }
.otl-all-chip { flex: none; min-height: 44px; padding: 0 var(--ot-space-3); border: 1px solid var(--ot-field); border-radius: var(--ot-radius-pill); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-all-chip[aria-pressed="true"] { border-color: var(--ot-text); background: var(--ot-text); color: var(--ot-bg); }
/* A phone's tab row is on top too (styles.ts), at times with the score under it. */
@media ${PHONE} {
  html:has(.otl-stick:not([data-loose])) .otl-all-card { --all-top: calc(var(--otl-stick-h, 48px) + env(safe-area-inset-top, 0px)); }
  html:has(.otl-stick:not([data-loose])):has(.otl-pinbar) .otl-all-card { --all-top: calc(var(--otl-stick-h, 48px) + 40px + env(safe-area-inset-top, 0px)); }
}
@container (min-width: 760px) {
  .otl-all-bar { flex-direction: row; align-items: center; justify-content: space-between; }
  .otl-all-views { flex: none; flex-wrap: nowrap; }
  :is(#app, .ots-frame) .otl-all-bar select { flex: none; }
}
.otl-all-tabs { display: flex; flex-wrap: wrap; gap: 2px; padding: 3px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otl-all-tabs button { flex: 1 0 auto; min-width: 32px; min-height: 44px; padding: 0 var(--ot-space-1); border: 0; border-radius: var(--ot-radius-sm); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-all-tabs button[aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); }
.otl-all-card > div > .otl-refresh { margin-top: var(--ot-space-3); }
/* The site scrolls a wide table inside itself, which would hold the heads inside it too. */
:is(#app, .ots-frame) table.otl-all { overflow: visible; }
.otl-all { width: 100%; border-collapse: collapse; }
.otl-all th, .otl-all td { padding: var(--ot-space-2) 0 var(--ot-space-2) var(--ot-space-2); border-top: 1px solid var(--ot-line); text-align: right; font-variant-numeric: tabular-nums; vertical-align: middle; }
/* The name takes what the figures leave, and wraps inside it. */
.otl-all th:first-child { width: 100%; max-width: 0; padding-left: 0; text-align: left; font-weight: 400; }
/* The site keeps table cells on one line; a name here wraps. */
.otl-all tbody th[scope="row"] { white-space: normal; }
.otl-all-name .op-meta > * { min-width: 0; overflow-wrap: anywhere; }
.otl-all thead th { position: sticky; top: calc(var(--all-top) + var(--all-bar)); z-index: 2; background: var(--ot-surface); border-top: 0; font-size: var(--ot-text-sm); font-weight: 600; letter-spacing: 0; text-transform: none; color: var(--ot-muted); white-space: nowrap; }
.otl-all thead button { min-height: 44px; min-width: 44px; padding: 0; border: 0; background: none; color: inherit; font: inherit; font-weight: 600; text-align: inherit; cursor: pointer; }
.otl-all thead [aria-sort] { color: var(--ot-text); }
.otl-all thead [aria-sort] button::after { content: " ↓"; }
.otl-all thead [aria-sort="ascending"] button::after { content: " ↑"; }
/* A row or name scrolled to by a keyboard stops below what stays on top. */
.otl-all tbody tr, .otl-all tbody :is(a, button) { scroll-margin-top: calc(var(--all-bar) + 52px); }
.otl-all td.otl-all-by { font-size: var(--ot-text-lg); font-weight: 700; color: var(--ot-text); }
.otl-all-place { flex: none; width: 1.6em; margin-right: calc(-1 * var(--ot-space-2)); color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; text-align: right; }
.otl-all-place::after { content: attr(data-place); }
.otl-all-is-free { color: var(--ot-accent-text); font-weight: 700; }
.otl-all-yours { padding: 0 6px; border: 1px solid var(--ot-accent-mark); border-radius: var(--ot-radius-pill); color: var(--ot-text); font-weight: 600; }
.otl-all-owner { display: inline-flex; align-items: center; gap: 4px; max-width: 100%; }
.otl-all-badge { display: inline-flex; flex: none; align-items: center; justify-content: center; min-width: 24px; height: 24px; border: 1px solid var(--ot-line); border-radius: 50%; font-size: var(--ot-text-xs); font-weight: 700; }
.otl-all-badge::after { content: attr(data-letters); }
/* Four to seven figures: a little closer together. */
.otl-all-use th, .otl-all-use td { padding-left: var(--ot-space-1); }
.otl-all-who { display: flex; align-items: center; gap: var(--ot-space-3); min-width: 0; }
.otl-all-name { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.otl-all .otl-all-wide { display: none; }
@media (min-width: 600px) { .otl-all .otl-all-wide { display: table-cell; } }
/* Large text on a phone: columns would leave the name no width, so a row stacks, its figures
 * named under it. 14em is under the narrowest phone at the usual text size (18em). The roles
 * in AllPlayers.tsx keep it a table to a screen reader. */
@container (max-width: 14em) {
  /* Stacked choices and heads would fill the screen: they scroll away with the page. */
  .otl-all-bar, .otl-all thead th { position: static; }
  .otl-all tbody tr, .otl-all tbody :is(a, button) { scroll-margin-top: 0; }
  .otl-all-place { width: auto; }
  .otl-all, .otl-all thead, .otl-all tbody { display: block; }
  .otl-all tr { display: flex; flex-wrap: wrap; column-gap: var(--ot-space-3); border-top: 1px solid var(--ot-line); }
  .otl-all thead tr { border-top: 0; }
  .otl-all th, .otl-all td, .otl-all th:first-child { display: block; width: auto; max-width: 100%; padding: var(--ot-space-1) 0; border-top: 0; text-align: left; }
  .otl-all tbody th:first-child { flex: 1 0 100%; }
  .otl-all .otl-all-wide { display: none; }
  .otl-all td[data-label]::before { content: attr(data-label) " "; color: var(--ot-muted); }
  .otl-all td { min-width: 0; white-space: normal; overflow-wrap: anywhere; }
  .otl-all-who { flex-wrap: wrap; }
  .otl-all-name { max-width: 100%; }
  .otl-all-name > * { min-width: 0; max-width: 100%; }
}
/* A phone: who has him is his team's disc alone, and the three use figures stand under the
 * name, each with its label, so no word of it is broken. */
@media ${PHONE} {
  .otl-all-owner-name { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .otl-all-owner .otl-all-badge { min-width: 20px; height: 20px; }
  .otl-all tbody th, .otl-all tbody td { padding-top: var(--ot-space-1); padding-bottom: var(--ot-space-1); }
  .otl-all .otl-all-place { display: none; }
  .otl-all .otl-all-who { gap: var(--ot-space-2); }
  /* A row stays within two lines of name and two beside it (76 px). */
  .otl-all .otl-all-name, .otl-all .otl-all-name * { line-height: 1.2; }
  .otl-all .otl-all-name .op-meta { row-gap: 0; }
  .otl-all-use, .otl-all-use thead, .otl-all-use tbody { display: block; }
  .otl-all-use tr { display: grid; grid-template-columns: repeat(auto-fit, minmax(max(5em, 30%), 1fr)); column-gap: var(--ot-space-2); border-top: 1px solid var(--ot-line); }
  /* The sort buttons wrap as words do, so large text never squeezes one. */
  .otl-all-use thead tr { display: flex; flex-wrap: wrap; column-gap: var(--ot-space-4); border-top: 0; }
  .otl-all-use th, .otl-all-use td, .otl-all-use th:first-child { display: block; width: auto; max-width: none; padding: var(--ot-space-1) 0; border: 0; text-align: left; }
  .otl-all-use tbody th, .otl-all-use tbody th:first-child { padding-bottom: 0; }
  .otl-all-use tbody td { padding-top: 0; }
  .otl-all-use tr > th:first-child { grid-column: 1 / -1; flex-basis: 100%; }
  .otl-all-use .otl-all-wide { display: none; }
  .otl-all-use td[data-label]::before { content: attr(data-short) " "; color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 500; }
  .otl-all-use td.otl-all-by { font-size: var(--ot-text-base); }
  .otl-all-use thead th { position: static; }
  .otl-all-use .otl-all-name { flex-direction: row; flex-wrap: wrap; align-items: baseline; column-gap: var(--ot-space-2); }
}
/* A laptop (AllWide.tsx): every column at once, under its group. */
.otl-all-full th, .otl-all-full td { padding-left: 6px; white-space: nowrap; }
.otl-all-full th:first-child { width: 1%; max-width: none; min-width: 190px; }
.otl-all-full tbody th[scope="row"] { white-space: nowrap; }
.otl-all-full thead { position: sticky; top: calc(var(--all-top) + var(--all-bar)); z-index: 2; background: var(--ot-surface); }
.otl-all-full thead th { position: static; }
.otl-all-full .otl-all-groups > * { height: 0; border-top: 0; padding-bottom: 0; text-align: center; font-size: var(--ot-text-xs); }
.otl-all-full .otl-all-groups th { border-bottom: 1px solid var(--ot-line); }
.otl-all-full thead button { min-width: 32px; }
.otl-all-full td.otl-all-by { font-size: var(--ot-text-base); }
.otl-all-full td.otl-all-meets, .otl-all-full thead th.otl-all-meets { text-align: left; }
/* One long team name must not push every figure away from the names. */
.otl-all-full .otl-all-owner-name { max-width: 11em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
/* A short screen (a phone on its side) has no room to spare either. */
@media (max-height: 500px) { .otl-all-bar, .otl-all thead th { position: static; } }
@media (forced-colors: active) { .otl-all-chip[aria-pressed="true"], .otl-all-tabs button[aria-pressed="true"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
`;
