/** A row that asks "What defenses give up" to open at a position: kept for the next time
 * the page is drawn. */
let wanted: string | null = null;

export function askPosition(position: string): void {
  wanted = position;
}

export function takePosition(): string | null {
  const taken = wanted;
  wanted = null;
  return taken;
}
