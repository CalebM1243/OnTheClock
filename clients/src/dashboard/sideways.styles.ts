import { SIDEWAYS_DRAFT } from "../site/wide";
import { PANEL_CSS } from "../ui/styles";

/** The live draft on a phone held sideways (#1513): the league, the clock and My team share one
 * row, and under the tabs the best pick stands beside the other options, which scroll while he
 * stays. The other tabs keep the whole width. An auction's box stays wide enough to read,
 * with the position buttons under it (#1572). For the draft page and a practice draft; the
 * extension's panel is narrow. */
const PANEL = ":is(#app > .otc, #app .otp-advice > .otc)";
/** An answer with a card and a list to put beside it. The search box counts as its list, so
 * the columns stay when nothing is found (#1572). */
const TWO = ".otc-fade:has(> :is(.otc-card, .otc-nominate) ~ :is(.otc-table, .otc-finder))";
/** What stands on the left: the best pick or the plan; in an auction who is up for bids,
 * else whom to put up on the person's turn to do so, else the money. */
const PUT_UP = "> .otc-nominate ~ .otc-money-card";
const LEAD = [
  "> :is(.otc-card-lead, .otc-plan, .otc-block)",
  "> .otc-nominate:has(~ .otc-money-card)",
  `:not(:has(> .otc-block, ${PUT_UP})) > .otc-money-card`,
];

/** The panel's styles as the two pages load them, with the panel. */
export const PAGE_PANEL_CSS = `${PANEL_CSS}
@media ${SIDEWAYS_DRAFT} {
  #app:has(> .otc) { height: 100dvh; min-height: 0; padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left); }
  ${PANEL} { display: grid; grid-template: "head clock foot" auto "main main main" minmax(0, 1fr) / auto minmax(0, 1fr) auto; column-gap: var(--ot-space-2); max-width: none; height: 100%; min-height: 0; overflow: hidden; }
  ${PANEL} > .otc-head { grid-area: head; padding: 6px 0 6px 12px; }
  ${PANEL} > .otc-head .otc-brand { max-width: 24vw; }
  ${PANEL} > .otc-clock { grid-area: clock; position: relative; align-self: center; min-height: 44px; margin: 6px 0; padding: 0 12px; box-shadow: none; }
  ${PANEL} > button.otc-foot { grid-area: foot; align-self: center; min-height: 44px; margin: 6px 12px 6px 0; padding: 0 12px; border: 0; border-radius: var(--ot-radius-md); }
  /* One row for the league, the clock and the team: their words stop growing where it is full. */
  ${PANEL} > .otc-clock .otc-clock-head { font-size: min(var(--ot-text-base), 2.4vw); }
  ${PANEL} > .otc-head .otc-brand { font-size: min(var(--ot-text-lg), 3.2vw); }
  ${PANEL} > .otc-head .otc-status, ${PANEL} > button.otc-foot { font-size: min(var(--ot-text-sm), 2.3vw); }
  ${PANEL} > .otc-foot .otc-foot-title { font-size: min(var(--ot-text-base), 1.85vw); }
  ${PANEL} .otc-tab { font-size: min(var(--ot-text-base), 2.7vw); }
  ${PANEL} > .otc-foot .otc-foot-main > :not(.otc-foot-line), ${PANEL} > .otc-foot .otc-foot-text { display: none; }
  /* What was just taken shares the tabs' line; notices, when there are any, stand above both. */
  ${PANEL} > .otc-main { grid-area: main; min-height: 0; display: grid; grid-template: repeat(6, auto) [tabs] auto [body] minmax(0, 1fr) / minmax(0, 62fr) minmax(0, 38fr); }
  ${PANEL} > .otc-main > * { grid-column: 1 / -1; }
  ${PANEL} > .otc-main > .otc-tabs { grid-row: tabs; margin-top: 0; padding-top: 0; padding-right: 38%; }
  ${PANEL} > .otc-main > .otc-taken { grid-area: tabs / 2; position: relative; z-index: 1; margin: 0 12px; text-align: right; }
  ${PANEL} .otc-tab { height: 40px; }
  ${PANEL} > .otc-main > :is(.otc-body, .otc-sheet) { grid-row: body; min-height: 0; overflow-y: auto; }
  ${PANEL} .otc-body > .otp-grid-box { flex: 1 1 auto; min-height: 0; max-height: none; }
  /* With the "Likely picks" switch over it the board keeps a height, and the tab scrolls. */
  ${PANEL} .otc-body > .otp-likely-switch ~ .otp-grid-box { flex: none; height: 200px; }
  ${PANEL} .otc-sheet-rows { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 24px; }
  ${PANEL} .otc-sheet-row:nth-child(2) { border-top: 0; }
  ${PANEL} .otc-body { container-type: size; padding-block: 8px; }
  ${PANEL} ${TWO} { display: grid; grid-template-columns: minmax(0, 45fr) minmax(0, 55fr); gap: 0 12px; align-items: start; }
  ${PANEL} ${TWO} > * { grid-column: 2; }
  ${LEAD.map((lead) => `${PANEL} ${TWO}${lead}`).join(", ")} { order: 0; grid-column: 1; grid-row: 1 / span 30; position: sticky; top: 0; box-sizing: border-box; max-height: 100cqh; margin: 0; padding: 8px 12px 10px; overflow-y: auto; scrollbar-width: none; --otc-name: calc(28 * var(--otc-u)); --otc-key: calc(28 * var(--otc-u)); --otc-face: 52px; }
  /* It scrolls when it is too tall; its lines never press together. */
  ${LEAD.map((lead) => `${PANEL} ${TWO}${lead} > *`).join(", ")} { flex-shrink: 0; }
  /* The money is last beside a player up for bids: the clock says what is left. */
  ${PANEL} ${TWO}:has(> .otc-block, ${PUT_UP}) > .otc-money-card { order: 1; margin-top: 12px; }
  ${PANEL} ${TWO} > .otc-dynasty { margin-bottom: 8px; padding: 8px 12px; }
  ${PANEL} .otc-finder { flex-direction: row; gap: 8px; margin-bottom: 8px; }
  ${PANEL} .otc-finder-top { flex: 1 1 auto; min-width: 0; max-width: 410px; }
  /* The box keeps room for a name, with the positions under it where both don't fit. */
  ${PANEL} .otc-finder:not(.otc-money-card ~ *) { flex-wrap: wrap; }
  ${PANEL} .otc-finder:not(.otc-money-card ~ *) .otc-finder-top { flex-basis: 240px; }
  ${PANEL} .otc-find-pos { flex-wrap: nowrap; align-items: center; }
  ${PANEL} .otc-find-btn { min-width: 40px; padding: 0 8px; }
  ${PANEL} .otc-money-card ~ .otc-finder { flex-wrap: wrap; }
  ${PANEL} .otc-money-card ~ .otc-finder .otc-finder-top { flex: 1 0 200px; }
  ${PANEL} .otc-money-card ~ .otc-finder .otc-find-btn { min-width: 40px; padding: 0 8px; }
  ${PANEL} .otc-fade[data-open] .otc-finder ~ .otc-nominate { display: none; }
  ${PANEL} ${TWO} .otc-row { min-height: 0; padding-block: 7px; }
  ${PANEL} ${TWO} .otc-row-head { padding-bottom: 4px; white-space: nowrap; }
  ${PANEL} ${TWO} .otc-table[data-cols="options"] :is(.otc-row, .otc-row-head) { grid-template-columns: calc(4px + 12 * var(--ot-u)) minmax(0, 1fr) calc(24px + 28 * var(--ot-u)) calc(24px + 28 * var(--ot-u)); }
  ${PANEL} ${TWO} .otc-table[data-cols="options-plain"] :is(.otc-row, .otc-row-head) { grid-template-columns: calc(4px + 12 * var(--ot-u)) minmax(0, 1fr) calc(24px + 28 * var(--ot-u)); }
  ${PANEL} ${TWO} .otc-plan-row { grid-template-columns: 16px minmax(0, 1fr) 52px; padding-block: 6px; }
  ${PANEL} ${TWO} .otc-head-short { display: inline; }
  /* On the shortest screens two rows still show whole in a wider font. */
  @media (max-width: 700px) { ${PANEL} ${TWO} .otc-table[data-cols] :is(.otc-row, .otc-row-head) { column-gap: 6px; } ${PANEL} ${TWO} .otc-row { padding-block: 4px; } ${PANEL} ${TWO} .otc-face { --otc-face: 30px; } }
  ${PANEL} ${TWO} .otc-head-full { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  ${PANEL} ${TWO} :is(.otc-plan, .otc-table[data-cols^="options"]) .otc-player-sub { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
}
`;
