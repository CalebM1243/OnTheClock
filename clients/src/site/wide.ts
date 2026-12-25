/**
 * A computer's width, in one place: every page from 1200 px up. Under that nothing here
 * applies, so phones and tablets keep their layout.
 *
 * - The frame grows with the window (`FRAME_WIDE`), up to 1480 px. The plain-HTML pages
 *   (guide, privacy, terms) repeat the same value and a test compares them.
 * - Reading text stops at a readable line however wide its card is.
 * - `.ots-beside`: a main column and a second one that stays in view while the first is read.
 * - `.ots-cards2`: a page of cards in two columns, each as tall as what it holds.
 * - `.ots-list2`: one long list of rows as two columns, read down and then across.
 */
export const WIDE_FROM = "(min-width: 1200px)";
export const FRAME_WIDE = "clamp(1180px, 92vw, 1480px)";

export const WIDE_CSS = `
@media ${WIDE_FROM} {
  .ots-frame { max-width: ${FRAME_WIDE}; }
  :where(.ots-frame) :where(p) { max-width: 85ch; }
  .ots-frame > .ot-sitefoot { align-items: center; justify-content: flex-start; margin-inline: 0; }
  .ots-frame > .ot-sitefoot a:first-of-type { margin-left: -12px; }
  .ot-sitefoot > .ot-theme-foot { order: 1; width: auto; margin: 0 0 0 auto; }
  .ots-beside { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: var(--ot-space-4); align-items: start; }
  .ots-beside > :last-child { position: sticky; top: var(--ot-space-4); }
  .ots-cards2.ots-cards2 { display: block; columns: 2; column-gap: var(--ot-space-4); }
  .ots-cards2 > * { break-inside: avoid; margin-bottom: var(--ot-space-4); }
  .ots-list2.ots-list2 { columns: 2; column-gap: var(--ot-space-8); }
  .ots-list2.ots-list2 > li:nth-child(n) { break-inside: avoid; border-top: 1px solid var(--ot-line); padding-block: 10px; }
}
/* What can be pressed answers the pointer, also where no page said how. */
@media (hover: hover) {
  .ots-frame summary:hover { color: var(--ot-text); text-decoration: underline; text-underline-offset: 4px; }
  .ots-frame summary:has(> :nth-child(2)):hover { background: var(--ot-raised); text-decoration: none; }
  .ots-frame :is(p, li, dd, small) a:hover { text-decoration-thickness: 2px; }
  :is(#app, .ots-frame) :is(input, select, textarea):hover:not(:disabled, :focus-visible) { border-color: var(--ot-muted); }
  .ots-frame :is(.otd-setup, .otf-actions, .otf-key) :is(button, a):hover:not(:disabled) { filter: brightness(1.12); }
}
`;
