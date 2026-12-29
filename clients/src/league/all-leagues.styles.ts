/** The page of all your leagues: one short card a league, so three or four fit a phone. */
export const ALL_LEAGUES_CSS = `
.ots-frame .ola-sum { margin: 0; text-wrap: balance; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); line-height: 1.15; font-weight: 700; color: var(--ot-text); }
.olp { display: flex; flex-direction: column; gap: var(--ot-space-3); min-width: 0; }
.olp > .otl-back, .ola-players { align-self: flex-start; }
.olp-half, .olp-short ul, .olp-row ul { list-style: none; margin: 0; padding: 0; }
.ots-frame .olp-short { margin: 0; padding: var(--ot-space-3) var(--ot-space-4); }
.ots-card.olp-short h2 { margin: 0 0 var(--ot-space-1); font-size: var(--ot-text-sm); }
.olp-short li span, .olp-club, .olp-held { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.olp-row { border-top: 1px solid var(--ot-line); }
.olp-row:first-child { border-top: 0; }
.olp-half + .olp-half .olp-row:first-child { border-top: 1px solid var(--ot-line); }
.olp-shorts { display: flex; flex-direction: column; gap: var(--ot-space-3); }
/* A laptop: the two short lists side by side, and the long one in two columns that read down,
 * then across. Two lists, so that opening a row in one moves nothing in the other. */
@media (min-width: 1000px) {
  .olp.olp { max-width: none; }
  .olp-shorts { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); align-items: start; }
  .olp-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--ot-space-5); align-items: start; }
  .olp-half + .olp-half .olp-row:first-child { border-top: 0; }
}
/* The list is a card like the two above it, and a laptop keeps a name near its points. */
.olp { max-width: 46em; }
.ots-frame .olp-list { padding: var(--ot-space-1) var(--ot-space-4); }
.olp-row summary { min-height: 44px; padding: var(--ot-space-2) 0; cursor: pointer; }
.olp-line { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-1) var(--ot-space-3); min-width: 0; padding-top: var(--ot-space-2); }
.olp-words { flex: 1 1 9em; min-width: 0; overflow-wrap: anywhere; }
.olp-held b { color: var(--ot-bad); font-weight: 600; }
.olp-points { margin-left: auto; font-variant-numeric: tabular-nums; font-weight: 600; }
.olp-row ul { padding: 0 0 var(--ot-space-2); }
.olp-row li a { display: inline-block; min-width: 0; padding: 12px 0; overflow-wrap: anywhere; }
.ola-list { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
@media (min-width: 900px) { .ola-list { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--ot-space-4); } }
.ots-frame .ola-list > .ola-card { position: relative; display: flex; flex-direction: column; gap: var(--ot-space-2); margin: 0; padding: var(--ot-space-3) var(--ot-space-4); min-width: 0; }
.ola-head { display: flex; align-items: baseline; gap: var(--ot-space-2); min-height: 22px; }
.ots-card .ola-head h2 { flex: 0 1 auto; margin: 0; min-width: 0; font-family: var(--ot-font); font-size: var(--ot-text-sm); font-weight: 650; }
/* The name is the button; its reach is the whole card. */
.ots-frame .ola-open { display: block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; min-height: 44px; margin: -14px 0; padding: 0; border: 0; background: none; color: var(--ot-text-2); font: inherit; text-align: left; white-space: nowrap; cursor: pointer; }
.ots-frame .ola-last { position: relative; }
.ola-open::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-lg); }
.ots-frame .ola-open:focus-visible { outline: none; }
.ola-open:focus-visible::after { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.ola-card:hover .ola-open { text-decoration: underline; text-underline-offset: 3px; }
.ola-card .ot-btn { position: relative; z-index: 1; }
.ola-site { flex: none; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.ola-by { flex: none; display: inline-flex; align-items: center; gap: 5px; margin-left: auto; color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 600; }
.ola-by[data-set] { color: var(--ot-good); font-weight: 700; }
/* The longer note wraps before the league's name is cut. */
.ots-card .ola-head [data-behind="true"] { flex: 0 99999 auto; min-width: 9.5em; text-wrap: balance; }
.ola-site b { color: var(--ot-good); font-weight: 700; }
/* How a finished league ended: its room is kept while it is read. */
.ola-end { min-height: 40px; }
.ola-card > .ot-btn { align-self: flex-start; }
.ola-end .ola-words strong, .ola-end .ola-line > span { white-space: normal; overflow-wrap: anywhere; }
.ola-end > .ots-icon { flex: none; color: var(--ot-accent-text); }
.ola-match, .ola-job { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2) var(--ot-space-3); min-width: 0; }
.ola-job .op-lead { margin: 0; }
.ola-words { flex: 1 1 7em; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.ola-words strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 700; line-height: 1.25; color: var(--ot-text); }
/* What to do is read in full, on two lines when one is too short. */
.ola-job .ola-words strong { white-space: normal; overflow-wrap: anywhere; }
.ola-line { display: flex; flex-wrap: wrap; gap: 0 5px; }
.ola-line > span, .ola-detail { max-width: 100%; box-sizing: border-box; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--ot-muted); font-size: var(--ot-text-sm); line-height: 1.3; }
.ola-line > span:first-child { white-space: normal; }
.ola-detail b { color: var(--ot-bad); font-weight: 600; }
.ola-who { white-space: normal; overflow-wrap: anywhere; }
.ola-score { white-space: nowrap; color: var(--ot-text-2); font-weight: 600; font-variant-numeric: tabular-nums; }
.ola-chance { flex: none; margin-left: auto; display: flex; flex-direction: column; align-items: flex-end; color: var(--ot-muted); font-size: var(--ot-text-xs); line-height: 1.2; }
.ola-chance strong { font-family: var(--ot-font-head); font-size: var(--ot-text-title); line-height: 1; color: var(--ot-text); font-variant-numeric: tabular-nums; }
.ola-bar { position: relative; display: flex; height: 6px; border-radius: var(--ot-radius-pill); background: var(--ot-raised); overflow: hidden; }
.ola-bar i { display: block; height: 100%; background: var(--ot-meter); }
.ola-bar i[data-gain] { background: var(--ot-good); box-shadow: inset 2px 0 0 var(--ot-meter-gap); }
.ola-bar[data-half="true"]::after { content: ""; position: absolute; inset: 0 auto 0 calc(50% - 1px); width: 2px; background: var(--ot-surface); }
@media (forced-colors: active) { .ola-bar { border: 1px solid CanvasText; } .ola-bar i { forced-color-adjust: none; } }
.ola-worth { flex: none; margin-left: auto; display: flex; flex-direction: column; align-items: flex-end; gap: 2px; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); line-height: 1.15; font-weight: 700; font-variant-numeric: tabular-nums; }
.ola-worth small { color: var(--ot-muted); font-family: var(--ot-font); font-size: var(--ot-text-xs); font-weight: 600; }
.ots-card .ola-news { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-card .ola-news[data-wait] > span { color: transparent; border-radius: var(--ot-radius-sm); background: var(--ot-waiting); }
.ots-card .ola-quiet { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-base); }
.ola-again { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-base); }
.ola-wait { display: flex; flex-direction: row; align-items: flex-start; gap: var(--ot-space-3); min-height: 100px; }
/* Held at the height the card had on the last visit: a low card's shapes are cut, not the card made taller. */
.ola-card[data-held] > .ola-wait { min-height: 0; overflow: hidden; }
.ola-check { align-self: flex-start; }
.ola-other { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-3); }
.ola-other > .ots-card { width: 100%; box-sizing: border-box; }
`;
