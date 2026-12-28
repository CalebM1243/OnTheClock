/** "All players" (AllPlayers.tsx): the filters and a table that fits a phone with name,
 * points and per game; the rest from 600 px. */
export const PLAYERS_CSS = `
.otl-all-card { display: flex; flex-direction: column; gap: var(--ot-space-3); container-type: inline-size; }
.otl-all-tabs { display: flex; flex-wrap: wrap; gap: 2px; padding: 3px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); }
.otl-all-tabs button { flex: 1 0 auto; min-width: 32px; min-height: 44px; padding: 0 var(--ot-space-1); border: 0; border-radius: var(--ot-radius-sm); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; cursor: pointer; }
.otl-all-tabs button[aria-pressed="true"] { background: var(--ot-text); color: var(--ot-bg); }
.otl-all-free { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.otl-all-card > div > .otl-refresh { margin-top: var(--ot-space-3); }
.otl-all { width: 100%; border-collapse: collapse; }
.otl-all th, .otl-all td { padding: var(--ot-space-2) 0 var(--ot-space-2) var(--ot-space-2); border-top: 1px solid var(--ot-line); text-align: right; font-variant-numeric: tabular-nums; vertical-align: middle; }
/* The name takes what the figures leave, and wraps inside it. */
.otl-all th:first-child { width: 100%; max-width: 0; padding-left: 0; text-align: left; font-weight: 400; }
/* The site keeps table cells on one line; a name here wraps. */
.otl-all tbody th[scope="row"] { white-space: normal; }
.otl-all-name .op-meta > * { min-width: 0; overflow-wrap: anywhere; }
.otl-all thead th { border-top: 0; font-size: var(--ot-text-sm); font-weight: 600; letter-spacing: 0; text-transform: none; color: var(--ot-muted); white-space: nowrap; }
.otl-all thead button { min-height: 44px; min-width: 44px; padding: 0; border: 0; background: none; color: inherit; font: inherit; font-weight: 600; text-align: inherit; cursor: pointer; }
.otl-all thead [aria-sort] { color: var(--ot-text); }
.otl-all thead [aria-sort] button::after { content: " ↓"; }
.otl-all thead [aria-sort="ascending"] button::after { content: " ↑"; }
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
@media (forced-colors: active) { .otl-all-tabs button[aria-pressed="true"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
`;
