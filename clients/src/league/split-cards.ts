/** Cards of very different heights in two columns on a laptop, filled by height. The order
 * stays: the left column is read first, then the right, and a phone shows one after the
 * other. Where to break comes from the cards' rows, not from the screen, so opening
 * something in a card never moves it to the other column. */

/** `items` cut in two where the taller part is shortest; `rows` is about how tall one is. */
export function twoColumns<T>(items: readonly T[], rows: (item: T) => number): readonly T[][] {
  const heights = items.map(rows);
  const total = heights.reduce((sum, height) => sum + height, 0);
  let cut = items.length;
  let best = total;
  let left = 0;
  heights.forEach((height, index) => {
    left += height;
    const taller = Math.max(left, total - left);
    if (taller <= best) [best, cut] = [taller, index + 1];
  });
  return [items.slice(0, cut), items.slice(cut)].filter((part) => part.length > 0);
}
