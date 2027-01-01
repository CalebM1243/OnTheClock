/** The row a drag at height `y` would put a line in: how many other rows start above it. */
export function dropAt(middles: readonly number[], y: number): number {
  return middles.filter((middle) => middle < y).length;
}
