/** The shape of the star button (ui/tags.tsx), the same in the panel and on the Board page.
 * Each gives its own size and colours. */
export const STAR_CSS = `
.otc-star { flex: none; display: grid; place-items: center; padding: 0; border: 0; background: transparent; cursor: pointer; }
.otc-star svg { fill: none; }
.otc-star[aria-pressed="true"] svg { fill: currentColor; }
`;
