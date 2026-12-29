/** The opponent and the mark after it in a player's row (Meets.tsx). */
export const MEETS_CSS = `
.otm { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 0 var(--ot-space-1); max-width: 100%; }
/* "at DAL" may break only where a row is too narrow for it (large text on a small phone). */
.otm-mark { white-space: nowrap; position: relative; z-index: 2; display: inline-flex; align-items: center; min-height: 40px; margin: -13px 0; padding: 0 2px; border: 0; background: none; color: var(--ot-muted); font: inherit; font-weight: 700; }
button.otm-mark { cursor: pointer; }
.otm-mark[data-shade="most"] { color: var(--ot-good); }
.otm-mark[data-shade="fewest"] { color: var(--ot-bad); }
`;

/** Two lineups share a phone's width: no room for the mark there, and the opponent takes the
 * place of the word "proj", which a screen reader still hears. */
export const BOTH_MEETS_CSS = `
@media (max-width: 599px) {
  .otvs-man .otm-mark, .otvs-meta:has(.otm) .otvs-dot { display: none; }
  .otvs-line:has(.otm) { column-gap: 3px; }
  .otvs-meta:has(.otm) .otvs-guess { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
}
`;

/** On a phone the mark goes only where the row doesn't wrap: a free player who would help
 * has no room for it. */
export const FREE_MEETS_CSS = `
@media (max-width: 599px) { .otl-slim:has(.otl-slim-gain) .otl-slim-row .otm-mark { display: none; } }
`;

/** The list of all players has a narrow name column on a phone. */
export const ALL_MEETS_CSS = `
@media (max-width: 599px) { .otl-all .otm-mark { display: none; } }
`;
