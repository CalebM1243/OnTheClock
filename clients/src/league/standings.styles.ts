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
  .ots-frame .otl-stand-heads { display: flex; justify-content: flex-end; max-width: none; margin: var(--ot-space-2) 0; color: var(--ot-muted); font-size: var(--ot-text-xs); text-align: right; }
  .otl-stand-heads span { width: 8.5rem; }
  .otl-stand-heads span:last-child { width: 6.5rem; }
}
/* Large text on a phone (#1018): a narrow row, in the text's own units. The record goes
 * under the team, the points may break, and the name keeps a line's worth of room. */
@container (max-width: 15em) {
  .otl-stand > li { flex-wrap: wrap; }
  .otl-stand .otl-team-words { flex-basis: 8em; }
  .otl-stand .otl-team-right { flex: 1 0 calc(100% - 3em); align-items: flex-start; text-align: left; }
  .otl-stand .otl-fig { text-align: left; }
  .otl-stand-pts span { white-space: normal; }
}
.ots-frame .otl-ended-champion { display: flex; align-items: center; gap: var(--ot-space-3); }
.ots-frame .otl-ended dl { display: grid; gap: var(--ot-space-2); margin: var(--ot-space-3) 0 0; }
.ots-frame .otl-ended dt { font-weight: 600; }
.ots-frame .otl-ended dd { margin: 0; overflow-wrap: anywhere; }
.ots-frame .otl-ended-teams { list-style: none; margin: var(--ot-space-1) 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-4); }
.ots-frame .otl-ended-teams li { display: flex; align-items: center; gap: var(--ot-space-2); min-width: 0; }
.ots-frame .otl-ended-link { min-height: 44px; padding: 0; border: 0; background: transparent; color: var(--ot-link); font: inherit; font-weight: 600; cursor: pointer; }
`;
