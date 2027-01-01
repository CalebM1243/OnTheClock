/** A leaguemate's habits in a few words for their closed row (#1970): the ones that differ
 * from the league, furthest first. A difference counts by the same limits as the server's
 * sentence (`habit_text` in scouting/report.py; tests/fixtures/habit-limits.json holds both
 * to them), so the row never says more than the opened text. */
import type { ShownHabit } from "../core/api.gen";

/** `SAME` in scouting/report.py: round averages this close are "about when the league does". */
const SAME = 0.5;
const MOST = 2;

const TAKES: Readonly<Record<string, string>> = {
  first_qb: "QB",
  first_te: "TE",
  first_k: "Kicker",
  first_def: "D/ST",
};
/** True of many, and dull: named only when nothing else differs. */
const DULL: ReadonlySet<string> = new Set(["first_k", "first_def"]);

type Habit = Pick<ShownHabit, "key" | "value" | "league">;

/** One habit's words, or null when it is about the league's or not one we word. */
export function shortWords({ key, value, league }: Habit): string | null {
  if (key === "adp_gap") {
    if (value - league > SAME / 2) return "Reaches ahead of the usual pick";
    if (league - value > SAME / 2) return "Lets players fall past the usual pick";
    return null;
  }
  const what = TAKES[key];
  if (what === undefined) return null;
  const round = `round ${value.toFixed(1)}`;
  if (value < league - SAME) return `${what} early, ${round}`;
  if (value > league + SAME) return `${what} late, ${round}`;
  return null;
}

/** The row's line: up to two habits after a middle dot, "" when none differs. */
export function shortHabits(habits: readonly Habit[]): string {
  const told = habits.flatMap((habit) => {
    const words = shortWords(habit);
    return words === null
      ? []
      : [{ words, far: Math.abs(habit.value - habit.league), dull: DULL.has(habit.key) }];
  });
  const lively = told.filter((habit) => !habit.dull);
  return (lively.length > 0 ? lively : told)
    .sort((a, b) => b.far - a.far)
    .slice(0, MOST)
    .map((habit) => habit.words)
    .join(" · ");
}
