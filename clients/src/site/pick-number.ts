/** The pick a team has in a round: back and forth, unless every round runs the same way.
 * `column` is its spot in the first round. */
export function pickNumber(teams: number, linear: boolean, round: number, column: number): number {
  const place = linear || round % 2 === 1 ? column : teams + 1 - column;
  return (round - 1) * teams + place;
}
