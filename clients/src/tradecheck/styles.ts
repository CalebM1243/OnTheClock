import { NARROW_CSS } from "../site/narrow.styles";

/** The trade check's own styles, over the shared look and the keeper page's search. */
export const TRADE_CHECK_CSS = `${NARROW_CSS}
.ottc-dynasty a { display: inline-block; padding-block: 3px; margin-block: -3px; }
@media (pointer: coarse) { .ottc-dynasty a { padding-block: 13px; margin-block: -13px; } }
.ottc-two { display: grid; gap: var(--ot-space-4); grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr)); }
.ottc-side { display: flex; flex-direction: column; gap: var(--ot-space-2); min-width: 0; }
.ottc-picked, .ottc-rows { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.ottc-picked li, .ottc-rows li { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-2); padding: 6px 6px 6px 10px; border-radius: var(--ot-radius-md); background: var(--ot-inset); min-height: 56px; }
.ottc-team { margin-top: var(--ot-space-4); }
.ottc-team > summary { font-weight: 600; min-height: 44px; }
.ottc-answer { margin-top: var(--ot-space-3); }
.ottc-verdict { font: 700 var(--ot-text-xl)/1.2 var(--ot-font-head); margin: 0; }
.ottc-worth { display: flex; flex-direction: column; align-items: flex-end; font-variant-numeric: tabular-nums; padding-right: var(--ot-space-2); }
.ottc-worth small { color: var(--ot-muted); font-size: var(--ot-text-xs); }
`;
