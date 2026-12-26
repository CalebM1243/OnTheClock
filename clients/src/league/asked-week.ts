/** A link to one week's recap: the week asked for, taken by the recap page when it opens. */
let asked: number | null = null;

export function askForWeek(week: number): void {
  asked = week;
}

export function takeAskedWeek(): number | null {
  const week = asked;
  asked = null;
  return week;
}
