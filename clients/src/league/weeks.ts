/** The weeks a gain or a loss counts, said one way on every page: "this week", "next 4 weeks". */
export const nextWeeks = (weeks: number): string =>
  weeks <= 1 ? "this week" : `next ${weeks} weeks`;
