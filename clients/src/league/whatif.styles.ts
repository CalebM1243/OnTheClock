import { WIDE_FROM } from "../site/wide";

/** The What if tab's own styles (after the league page's shared ones). */
export const WHATIF_CSS = `
.otl-topcard .otl-platforms[aria-label="Trades to count"] { margin-bottom: var(--ot-space-4); }
.otw-standings > li { min-height: 52px; padding: 6px 0; }
/* The switches stay beside the standings they change. */
@media ${WIDE_FROM} { .otl-page > .otw-switches { position: sticky; top: var(--ot-space-4); } }
.otl-teams > .otw-cut + li { border-top: 2px dashed var(--ot-accent-line); }
.otw-trade { display: flex; align-items: flex-start; gap: var(--ot-space-3); width: 100%; min-height: 44px; cursor: pointer; }
.otw-got { color: var(--ot-text-2); font-size: var(--ot-text-sm); overflow-wrap: anywhere; }
/* A checkbox drawn as a switch: on means the trade counts. */
.otw-trade input { appearance: none; position: relative; flex: none; width: 44px; height: 26px; margin: 0; border-radius: var(--ot-radius-pill); border: 1px solid var(--ot-field); background: var(--ot-raised); cursor: pointer; transition: background .15s; }
.otw-trade input::after { content: ""; position: absolute; top: 3px; left: 3px; width: 18px; height: 18px; border-radius: 50%; background: var(--ot-muted); transition: transform .15s; }
.otw-trade input:checked { background: var(--ot-text); border-color: var(--ot-text); }
.otw-trade input:checked::after { transform: translateX(18px); background: var(--ot-bg); }
.otw-trade input:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
@media (prefers-reduced-motion: reduce) { .otw-trade input, .otw-trade input::after { transition: none; } }
@media (forced-colors: active) { .otw-trade input { appearance: auto; } .otw-trade input::after { display: none; } }
`;
