/** The Standings page's styles. */
export const STANDINGS_CSS = `
.otl-stand-place { display: flex; align-items: baseline; gap: var(--ot-space-2); margin: 0; }
.otl-stand-place strong { font-family: var(--ot-font-head); font-size: var(--ot-text-giant); font-weight: 700; line-height: 1; font-variant-numeric: tabular-nums; }
.otl-stand-place span { color: var(--ot-text-2); }
.otl-stand-you .otl-team-sub { margin: var(--ot-space-1) 0 0; }
.ots-frame .otl-stand-held { margin: var(--ot-space-2) 0 0; font-weight: 600; }
.otl-stand-switch { display: flex; flex-direction: column; gap: var(--ot-space-1); margin: var(--ot-space-2) 0 var(--ot-space-3); }
.otl-stand-switch > p { margin: 0; }
.otl-stand-move { font-family: var(--ot-font); font-size: var(--ot-text-xs); line-height: 1.1; white-space: nowrap; }
.otl-stand-move[data-move="up"] { color: var(--ot-good); }
.otl-stand-move[data-move="down"] { color: var(--ot-bad); }
/* Under the last playoff place. */
.otl-stand > li[data-cut="true"] { box-shadow: 0 2px 0 var(--ot-accent-mark); }
.otl-stand-sub { display: flex; flex-wrap: wrap; align-items: center; gap: 4px .9em; }
.otl-stand-pts { display: flex; flex-wrap: wrap; gap: 0 .7em; font-variant-numeric: tabular-nums; }
/* With two views, a row's height must not hang on how wide this week's numbers are. */
@media (max-width: 899.9px) {
  .otl-stand[data-views] .otl-stand-pts { flex-direction: column; }
  .otl-stand[data-views] .otl-fig { min-width: 4.5rem; }
}
/* The last five results: a letter each, so the color is never the only sign. */
.otl-stand-form { display: inline-flex; flex-wrap: wrap; gap: 3px; }
.otl-stand-form span { display: grid; place-items: center; width: 1.5em; height: 1.5em; border-radius: var(--ot-radius-sm); background: var(--ot-raised); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 700; line-height: 1; }
.otl-stand-form span[data-result="W"] { background: var(--ot-good-bg); color: var(--ot-good); }
.otl-stand-form span[data-result="L"] { background: var(--ot-bad-bg); color: var(--ot-bad); }
.otl-stand-games { margin: 0 0 var(--ot-space-3); padding: 0; list-style: none; }
.otl-stand-games li { display: flex; align-items: baseline; gap: var(--ot-space-3); min-height: 36px; padding: 6px 0; box-sizing: border-box; border-top: 1px solid var(--ot-line); }
.otl-stand-week { flex: none; width: 4.2em; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-stand-who2 { flex: 1 1 0; min-width: 0; overflow-wrap: anywhere; }
.otl-stand-who2 span[data-result="W"] { color: var(--ot-good); font-weight: 600; }
.otl-stand-who2 span[data-result="L"] { color: var(--ot-bad); font-weight: 600; }
.otl-stand-score { flex: none; font-variant-numeric: tabular-nums; color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-stand-pts span { white-space: nowrap; }
.otl-stand .otl-meter { max-width: 14rem; }
/* A laptop: the points stand in columns of their own, under their names. */
.otl-stand-wide, .otl-stand-heads { display: none; }
@media (min-width: 900px) {
  .otl-stand-cols { display: flex; align-items: center; }
  .otl-stand-wide { display: block; width: 8.5rem; font-variant-numeric: tabular-nums; color: var(--ot-text-2); }
  .otl-stand-cols .otl-fig { width: 6.5rem; }
  .otl-stand .otl-stand-pts { display: none; }
  .otl-stand .otl-meter { max-width: 22rem; }
  /* An opened team: its games beside its players, so no line runs the width of the card. */
  .otl-stand-roster { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); align-items: start; gap: 0 var(--ot-space-8); }
  .otl-stand-roster > :only-child { grid-column: 1 / -1; }
  .ots-frame .otl-stand-heads { display: flex; justify-content: flex-end; max-width: none; margin: var(--ot-space-2) 0; color: var(--ot-muted); font-size: var(--ot-text-xs); text-align: right; }
  .otl-stand-heads span { width: 8.5rem; }
  .otl-stand-heads span:last-child { width: 6.5rem; }
  /* The mark that a row opens stands after the record. */
  .otl-stand-heads[data-opens="true"] { padding-right: calc(16px + var(--ot-space-3)); }
}
/* Large text on a phone (#1018): a narrow row, in the text's own units. The record goes
 * under the team, the points may break, and the name keeps a line's worth of room. */
@container (max-width: 15em) {
  .ots-frame .otl-stand-row, .otl-stand > li { flex-wrap: wrap; }
  .otl-stand .otl-team-words { flex-basis: 8em; }
  .otl-stand .otl-team-right { flex: 1 0 calc(100% - 3em); align-items: flex-start; text-align: left; }
  .otl-stand .otl-fig { text-align: left; }
  .otl-stand-pts span { white-space: normal; }
}
/* A row that opens: the button is the line, the players come under it. */
.otl-stand > li[data-opens] { display: block; padding: 0; }
.ots-frame .otl-stand-row { display: flex; align-items: center; gap: var(--ot-space-3); width: 100%; min-height: 60px; padding: 10px 0; box-sizing: border-box; border: 0; border-radius: 0; background: none; box-shadow: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.ots-frame .otl-stand-row:hover { background: color-mix(in srgb, var(--ot-text) 5%, transparent); }
.otl-stand-row > svg { flex: none; color: var(--ot-muted); transition: transform var(--ot-fast); }
.otl-stand-row[aria-expanded="true"] > svg { transform: rotate(90deg); }
@media (prefers-reduced-motion: reduce) { .otl-stand-row > svg { transition: none; } }
.otl-stand-roster { padding: 0 0 var(--ot-space-3) calc(max(24px, 1.1 * var(--ot-text-lg)) + var(--ot-space-3)); animation: ot-in var(--ot-fast) ease-out; }
.otl-stand-players { margin: 0; padding: 0; list-style: none; }
.otl-stand-players li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 52px; padding: 6px 0; box-sizing: border-box; border-top: 1px solid var(--ot-line); }
.otl-stand-who { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 2px; overflow-wrap: anywhere; }
.otl-stand-ir { padding: 0 6px; border-radius: var(--ot-radius-sm); background: var(--ot-raised); color: var(--ot-text-2); font-size: var(--ot-text-xs); }
.otl-stand-wait { margin: 0; padding: var(--ot-space-2) 0; color: var(--ot-text-2); }
.otl-stand-roster .otl-note { margin-top: var(--ot-space-2); }
`;
