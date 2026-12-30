import { SIDEWAYS_DRAFT } from "../../site/wide";

/** The draft night plan card, a snake's and an auction's. On the live page it stands in the panel
 * under the advice, which keeps most of the room; a phone held sideways has none to give. */
export const PLAN_NOW_CSS = `
.otc-plan h3 { margin: 0; font-size: var(--ot-text-sm); }
.otc-plan ol { margin: 0; padding-left: 1.4em; }
.otc-plan li[data-next] > span { font-weight: 700; }
.otc-plan p { margin: 4px 0 0; }
.otc-plan-fold { background: none; border: 0; padding: 0; min-height: 44px; color: inherit; font: inherit; font-weight: 700; text-align: left; cursor: pointer; }
.otc-plan-fold::after { content: ""; display: inline-block; width: 0.4em; height: 0.4em; margin-left: 0.6em; border: solid currentColor; border-width: 0 2px 2px 0; transform: translateY(0.05em) rotate(-135deg); }
.otc-plan-fold[aria-expanded="true"]::after { transform: translateY(-0.2em) rotate(45deg); }
.otc-main > .otc-plan { flex: none; gap: var(--ot-space-1); max-height: min(22vh, 13rem); overflow-y: auto; margin: 0 12px 10px; padding: var(--ot-space-1) var(--ot-space-3) var(--ot-space-2); }
@media ${SIDEWAYS_DRAFT} { .otc-main > .otc-plan { display: none; } }
`;
