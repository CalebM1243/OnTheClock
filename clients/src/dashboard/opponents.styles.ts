/** The Opponents tab with faces (`OpponentsPhone.tsx`): the live Draft page and a practice
 * draft, never the extension's panel. */
export const OPPONENTS_CSS = `
.otd-opps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; flex-shrink: 0; overflow: hidden; border-radius: var(--ot-radius-lg); background: var(--raised); box-shadow: var(--card-shadow, none); }
.otd-opps[data-after="true"] { background: var(--row); }
.otd-opp { position: relative; padding: 0 12px 6px; }
.otd-opp + .otd-opp { border-top: 1px solid var(--line-soft); }
.otd-opp[data-clock="true"] { background: linear-gradient(100deg, var(--accent-bg), var(--raised) 55%); }
.otd-opp-top { box-sizing: border-box; width: 100%; min-height: 32px; padding: 6px 0 2px; border: 0; background: none; display: flex; align-items: center; gap: 0 8px; font: inherit; text-align: left; color: inherit; cursor: pointer; }
/* A closed team opens wherever it is tapped, apart from the names, which open the player. */
.otd-opp-top::after { content: ""; position: absolute; inset: 0; }
.otd-opp[data-open="true"] .otd-opp-top { position: relative; flex-wrap: wrap; }
.otd-opp-top:focus-visible { outline: none; }
.otd-opp-top:focus-visible::after { outline: 2px solid var(--link); outline-offset: -2px; border-radius: var(--ot-radius-lg); }
.otd-opp-name { flex: 1 1 0; min-width: 5em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--ot-text-base); font-weight: 650; }
.otd-opp[data-open="true"] .otd-opp-name { white-space: normal; overflow-wrap: anywhere; }
.otd-opps[data-after="true"] .otd-opp-name { color: var(--soft); }
.otd-opp-top .otc-opp-roster { flex: 0 1 auto; font-size: var(--ot-text-xs); }
.otd-opp-top .otc-badge { flex: none; white-space: nowrap; }
.otd-opp[data-open="true"] .otd-opp-top .otc-opp-roster { order: 1; flex-basis: 100%; font-size: var(--ot-text-sm); }
.otd-opp-auto { flex: none; font-size: var(--ot-text-xs); font-weight: 600; color: var(--soft); }
.otd-opp-next { flex: none; font-size: var(--ot-text-sm); color: var(--muted); }
.otd-opp-top > svg { flex: none; fill: none; stroke: var(--muted); stroke-width: 2.5; stroke-linecap: round; stroke-linejoin: round; }
.otd-opps[data-after="true"] .otd-opp-top { min-height: 38px; padding-bottom: 6px; }
.otd-opps[data-after="true"] .otd-opp { padding-bottom: 0; }
.otd-opp-body { display: flex; flex-direction: column; gap: 8px; }
.otd-opps[data-after="true"] [data-open="true"] .otd-opp-body { padding-bottom: 10px; }
.otd-opp[data-open="true"] .otd-opp-body { padding-block: 4px; }
.otd-opp-body .otc-turn-player button { position: relative; z-index: 1; }
.otd-opp-body .otc-turn-likely li { min-height: 30px; }
.otd-opp-who { display: flex; align-items: center; gap: 10px; font-size: var(--ot-text-sm); color: var(--muted); }
.otd-opp-who .otc-seg { flex: 1; }
@media (pointer: coarse) { .otd-opps[data-after="true"] .otd-opp-top { min-height: 44px; } }
`;
