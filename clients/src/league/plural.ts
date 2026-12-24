/** "1 week", "2 weeks": a count with its noun in the right number. */
export function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}
