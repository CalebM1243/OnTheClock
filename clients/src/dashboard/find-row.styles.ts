/** The position buttons over a list, on a phone: one row that slides (#3080). They took two,
 * with "K" and "DEF" alone on the second. The row runs to the screen's edge, so that a cut
 * button says there is more, and the chosen one stays in sight. For the live Draft page and a
 * practice draft; the extension's panel keeps its own. */
export const FIND_ROW_CSS = `
@media (max-width: 639px) {
  .otc-find-pos[role="group"] { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; overscroll-behavior-x: contain; margin: -4px -12px -4px -4px; padding: 4px 12px 4px 4px; }
  .otc-find-pos[role="group"] > .otc-find-btn { flex: none; }
  .otc-find-pos[role="group"] > .otc-find-btn[aria-pressed="true"]:not(.otc-find-mine) { position: sticky; left: 0; right: 0; z-index: 1; }
}
`;
