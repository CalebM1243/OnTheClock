/** "#draft/board" asks for the colored draft board (league/ResultBoard.tsx). The page
 * clears its address as it opens, so the wish is noted then and taken by the card. */
let wished = false;

export function wishBoard(): void {
  wished = true;
}

export function takeBoardWish(): boolean {
  const taken = wished;
  wished = false;
  return taken;
}
