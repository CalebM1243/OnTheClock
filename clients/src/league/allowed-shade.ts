/** How strongly a figure is shaded: by its place within its column, in four steps.
 * 4 gives up the most. Tied places shade alike, and the place is always written too. */
export function shadeOf(place: number, count: number): 1 | 2 | 3 | 4 {
  const quarter = Math.floor(((place - 1) * 4) / Math.max(count, 1));
  return (4 - Math.min(Math.max(quarter, 0), 3)) as 1 | 2 | 3 | 4;
}

/** How much of the amber each step mixes into the card. 1 has no color. */
export const SHADE_PERCENT = { 2: 10, 3: 20, 4: 32 } as const;
