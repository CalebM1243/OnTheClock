/** A season is being played from 9 September to 10 January: "Since last season" (#3121)
 * says nothing then, so nothing of it is read. */
export function offSeason(today: Date): boolean {
  const day = (today.getMonth() + 1) * 100 + today.getDate();
  return day >= 111 && day < 909;
}
