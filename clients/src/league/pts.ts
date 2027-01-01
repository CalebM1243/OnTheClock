/** Points in a sentence: one decimal, two for a few hundredths that would read as none. */
export function pts(value: number): string {
  const text = value.toFixed(1);
  return Math.abs(value) >= 0.005 && Number(text) === 0 ? value.toFixed(2) : text;
}

/** The two scores of a game: one decimal, unless that would show them as equal when they
 * are not, then both get two. */
export function gamePts(first: number, second: number): readonly [string, string] {
  const places = first !== second && first.toFixed(1) === second.toFixed(1) ? 2 : 1;
  return [first.toFixed(places), second.toFixed(places)];
}
