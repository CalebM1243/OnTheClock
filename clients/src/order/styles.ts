/** The draft order page's own styles. */
export const ORDER_CSS = `
.oto-page { width: 100%; max-width: 640px; }
/* A laptop holds the teams and the way of drawing side by side, with the button in sight. */
@media (min-width: 900px) {
  .oto-page.oto-entry { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); max-width: 1040px; align-items: start; }
  .oto-entry > .oto-note { grid-column: 1 / -1; }
}
.ots-card.oto-card, .oto-card form { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-3); }
.oto-card form { align-self: stretch; }
.ots-page .oto-card h2 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.oto-note, .oto-problem { margin: 0; }
.oto-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.oto-problem { color: var(--ot-bad); }
.oto-paste { align-self: stretch; }
.oto-paste summary { cursor: pointer; min-height: var(--ot-control); display: flex; align-items: center; font-weight: 600; }
.oto-paste label { display: flex; flex-direction: column; gap: var(--ot-space-1); margin-bottom: var(--ot-space-2); }
:is(#app, .ots-frame) .oto-paste textarea { width: 100%; max-width: 420px; padding-block: var(--ot-space-2); }
.oto-teams, .oto-order { list-style: none; margin: 0; padding: 0; align-self: stretch; }
.oto-team { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-1) var(--ot-space-2); margin-bottom: var(--ot-space-2); }
:is(#app, .ots-frame) .oto-team .oto-name { flex: 1 1 0; width: 0; max-width: 420px; }
.oto-remove { min-width: var(--ot-control); }
.oto-balls { flex-basis: 100%; display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); font-size: var(--ot-text-sm); }
.oto-balls label { display: flex; align-items: center; gap: var(--ot-space-2); }
:is(#app, .ots-frame) .oto-balls input { width: 6em; }
.oto-chance { color: var(--ot-muted); }
.oto-latest { align-self: stretch; display: flex; flex-direction: column; align-items: center; text-align: center; min-height: 6em; justify-content: center; }
.oto-latest small { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.oto-latest strong { font: 700 var(--ot-text-title)/1.15 var(--ot-font-head); overflow-wrap: anywhere; }
.oto-buttons { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.oto-buttons textarea { flex-basis: 100%; }
.oto-order li { display: flex; align-items: center; gap: var(--ot-space-3); min-height: 44px; border-top: 1px solid var(--ot-line); }
.oto-order li b { flex: none; width: 2em; text-align: right; color: var(--ot-accent-text); font-variant-numeric: tabular-nums; }
.oto-order li > span { flex: 1; min-width: 0; overflow-wrap: anywhere; font-weight: 600; }
.oto-order li[data-open="false"] > span { border-bottom: 2px dashed var(--ot-line); height: 0; }
.oto-order small { color: var(--ot-muted); white-space: nowrap; }
`;
