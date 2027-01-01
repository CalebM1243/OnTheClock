/** A value as it is written: a small minus that rounds to nothing is "0", not "-0". */
export function written(value: number, places = 0): string {
  const words = value.toFixed(places);
  return Number(words) === 0 ? words.replace("-", "") : words;
}
