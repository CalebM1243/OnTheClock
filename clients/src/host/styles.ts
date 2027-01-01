/** Hosting a draft: the set-up, the running draft, the TV window and the printed lists. */
export const HOST_CSS = `
.oth-setup, .oth-run { display: flex; flex-direction: column; gap: var(--ot-space-4); min-width: 0; }
.oth-row { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--ot-space-3); border: 0; margin: 0; padding: 0; }
.oth-row legend { padding: 0; margin-bottom: var(--ot-space-2); font-weight: 600; }
.oth-row:empty { display: none; }
.oth-names, .oth-number, .oth-search label { display: flex; flex-direction: column; gap: var(--ot-space-1); }
.oth-names textarea { max-width: 420px; }
/* A laptop holds the teams and the rules side by side, with no scrolling to the button. */
@media (min-width: 900px) {
  .oth-setup { display: grid; grid-template-columns: minmax(0, 420px) minmax(0, 1fr); column-gap: var(--ot-space-6); align-content: start; }
  .oth-setup > * { grid-column: 2; }
  .oth-setup > .oth-names { grid-column: 1; grid-row: 1 / span 5; align-self: start; }
}
.oth-number { min-width: 0; max-width: 100%; }
.oth-number select { max-width: 100%; }
.oth-number input { width: 72px; }
.oth-note { margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.oth-check { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 44px; }
.oth-up { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: var(--ot-space-4); margin: 0; }
.oth-up p { display: flex; flex-direction: column; margin: 0; min-width: 0; }
.oth-up strong { font-family: var(--ot-font-head); font-size: var(--ot-text-display); line-height: 1.1; overflow-wrap: anywhere; }
.oth-label { color: var(--ot-muted); font-size: var(--ot-text-md); }
.oth-time { font-family: var(--ot-font-head); font-size: var(--ot-text-big); font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1; }
.oth-search { display: flex; flex-direction: column; gap: var(--ot-space-2); }
.oth-search input { min-height: 48px; font-size: var(--ot-text-lg); max-width: 520px; }
.oth-found { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-1); max-width: 520px; }
.oth-found button { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); width: 100%; min-height: 44px; padding: var(--ot-space-2) var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-sm); background: var(--ot-surface); color: var(--ot-text); font: inherit; text-align: left; cursor: pointer; }
.oth-found button[data-at] { border-color: var(--ot-accent-mark); box-shadow: 0 0 0 1px var(--ot-accent-mark); }
.oth-found button:disabled { cursor: default; color: var(--ot-muted); }
.oth-found span { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.oth-byhand { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); font-size: var(--ot-text-sm); }
.oth-change { display: grid; gap: var(--ot-space-3); }
.oth-change h2 { margin: 0; }
.oth-scroll { overflow: auto; max-width: 100%; }
.oth-board { border-collapse: separate; border-spacing: 4px; width: 100%; }
.oth-board th { min-width: 104px; font-size: var(--ot-text-sm); overflow-wrap: anywhere; vertical-align: bottom; }
.oth-board td { min-width: 104px; padding: 0; border-radius: var(--ot-radius-sm); background: var(--ot-surface); vertical-align: top; }
.oth-cell { position: relative; display: flex; flex-direction: column; box-sizing: border-box; width: 100%; min-width: 104px; min-height: 60px; padding: var(--ot-space-1) var(--ot-space-2); border: 0; border-radius: var(--ot-radius-sm); background: transparent; color: var(--ot-text); font: inherit; text-align: left; }
button.oth-cell { cursor: pointer; }
.oth-no, .oth-pos { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.oth-player { font-size: var(--ot-text-sm); font-weight: 700; overflow-wrap: anywhere; }
.oth-board td[data-pos] { border-left: 4px solid var(--ot-muted); }
.oth-board td[data-pos="qb"] { border-left-color: var(--ot-pos-qb); }
.oth-board td[data-pos="rb"] { border-left-color: var(--ot-pos-rb); }
.oth-board td[data-pos="wr"] { border-left-color: var(--ot-pos-wr); }
.oth-board td[data-pos="te"] { border-left-color: var(--ot-pos-te); }
.oth-board td[data-pos="k"] { border-left-color: var(--ot-pos-k); }
.oth-board td[data-pos="def"] { border-left-color: var(--ot-pos-def); }
.oth-board td[data-now] { box-shadow: 0 0 0 2px var(--ot-accent-mark); }
.oth-board td { position: relative; }
/* A logo only where the row is tall enough: the box covers the cell and is measured. */
.oth-club { position: absolute; inset: 0; container-type: size; pointer-events: none; }
.oth-club img { display: none; position: absolute; right: 3px; bottom: 3px; width: 22px; height: 22px; object-fit: contain; }
@container (min-height: 56px) and (min-width: 80px) { .oth-club img { display: block; } }
.oth-switch { align-self: flex-start; }
.oth-teams { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: var(--ot-space-3); }
.oth-team { min-width: 0; padding: var(--ot-space-2) var(--ot-space-3); border-radius: var(--ot-radius-sm); background: var(--ot-surface); }
.oth-team[data-now] { box-shadow: 0 0 0 2px var(--ot-accent-mark); }
.oth-team h2 { margin: 0 0 var(--ot-space-1); font-size: var(--ot-text-md); overflow-wrap: anywhere; }
.oth-team ul { list-style: none; margin: 0; padding: 0; }
.oth-team li { display: flex; gap: var(--ot-space-2); overflow-wrap: anywhere; }
.oth-team li b { flex: none; width: 2.6em; color: var(--ot-muted); font-size: var(--ot-text-xs); align-self: center; }
.oth-team li span { min-width: 0; font-weight: 700; }
.oth-team li[data-empty] span { font-weight: 400; color: var(--ot-muted); }
.oth-bench { margin: var(--ot-space-1) 0 0; font-size: var(--ot-text-sm); color: var(--ot-muted); overflow-wrap: anywhere; }
@media (max-width: 599px) { .oth-team[data-now] { order: -1; } }
.oth-lists { display: none; }
.oth-tv { position: fixed; inset: 0; display: flex; flex-direction: column; gap: var(--ot-space-3); padding: var(--ot-space-4); box-sizing: border-box; background: var(--ot-bg); color: var(--ot-text); }
.oth-tv h1 { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-title); }
.oth-tv-top { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-5); }
.oth-tv-top .oth-up { flex: 1; }
.oth-tv .oth-up strong { font-size: var(--ot-text-hero); }
.oth-tv .oth-time { font-size: var(--ot-text-giant); }
.oth-tv .oth-scroll { flex: 1; min-height: 0; }
.oth-tv .oth-board { table-layout: fixed; }
.oth-tv .oth-board th, .oth-tv .oth-board td, .oth-tv .oth-cell { min-width: 0; }
.oth-tv .oth-cell { min-height: 0; line-height: 1.1; padding: 2px var(--ot-space-1); }
.oth-tv .oth-board { border-spacing: 3px; height: 100%; }
.oth-tv .oth-player { font-size: var(--ot-text-md); }
.oth-tv .oth-teams { flex: 1; min-height: 0; overflow: auto; grid-template-columns: repeat(var(--cols), minmax(0, 1fr)); grid-auto-rows: minmax(min-content, 1fr); }
.oth-tv .oth-team li { font-size: var(--ot-text-md); line-height: 1.3; }
@media (max-height: 800px) { .oth-tv .oth-team li, .oth-tv .oth-bench { font-size: var(--ot-text-xs); line-height: 1.25; } .oth-tv .oth-team h2 { font-size: var(--ot-text-sm); } }
/* The TV window on an upright phone: the head wraps, and what can't fit scrolls. */
@media (max-width: 599px) {
  .oth-tv { gap: var(--ot-space-2); padding: var(--ot-space-2); }
  .oth-tv-top { flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-3); }
  .oth-tv-top > .oth-up, .oth-tv-top > .oth-tv-block { flex: 1 1 100%; }
  .oth-tv .oth-up strong, .oth-tv .oth-time { font-size: var(--ot-text-hero); }
  .oth-tv .oth-board { width: max(100%, 900px); }
  .oth-tv .oth-teams { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.oth-card .op-pic { --d: 176px; margin-bottom: var(--ot-space-3); }
@media (max-height: 800px) { .oth-card .op-pic { --d: 128px; } }
.oth-tv .tvr { inset: var(--ot-space-3); }
.oth-away { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); z-index: 1; padding: var(--ot-space-5) var(--ot-space-7); border: 2px solid var(--ot-accent-mark); border-radius: var(--ot-radius-lg); background: var(--ot-surface); text-align: center; box-shadow: 0 12px 48px rgba(0, 0, 0, 0.5); }
.oth-away p { margin: 0; font-family: var(--ot-font-head); font-size: var(--ot-text-hero); font-weight: 700; }
.oth-away p.oth-away-time { font-size: var(--ot-text-giant); font-variant-numeric: tabular-nums; line-height: 1; }
.oth-tv-new { position: absolute; left: 0; right: 0; bottom: var(--ot-space-7); display: flex; justify-content: center; pointer-events: none; }
.oth-card { max-width: 90vw; padding: var(--ot-space-5) var(--ot-space-7); border: 2px solid var(--ot-accent-mark); border-radius: var(--ot-radius-lg); background: var(--ot-surface); text-align: center; box-shadow: 0 12px 48px rgba(0, 0, 0, 0.5); }
.oth-card p { margin: 0; font-size: var(--ot-text-xl); color: var(--ot-muted); }
.oth-card p.oth-card-name { font-family: var(--ot-font-head); font-size: var(--ot-text-giant); font-weight: 700; line-height: 1.05; color: var(--ot-text); }
.oth-printnote { flex: 1 0 100%; margin: 0; color: var(--ot-muted); font-size: var(--ot-text-sm); }
@media print {
  .oth-frame > :not(.ots-page), .oth-frame .ots-page > :not(.oth-lists) { display: none !important; }
  html, body, .oth-frame, .oth-frame .ots-page { background: #fff !important; color: #000; }
  .oth-lists { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px; color: #000; }
  .oth-lists section { break-inside: avoid; }
  .oth-lists h2 { margin: 0 0 4px; }
  .oth-lists ul { list-style: none; margin: 0; padding: 0; }
}
`;
