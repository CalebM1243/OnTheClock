/** The best picks for the weeks left: each club once, the chance of winning every week as
 * high as it can be. An assignment problem, solved exactly (the Hungarian method). Pure. */

/** A club's chance of winning in each week it plays. */
export type Chances = ReadonlyMap<string, ReadonlyMap<number, number>>;
/** The club picked in each week. */
export type Picks = ReadonlyMap<number, string>;

/** Cheaper than no pick at all, which is cheaper than a pick that can't be made. */
const NOBODY = 1_000;
const NEVER = 1_000_000;

interface State {
  readonly cost: readonly (readonly number[])[];
  /** Potentials of rows and columns, and the row holding each column; all 1-based. */
  readonly u: number[];
  readonly v: number[];
  readonly held: number[];
}

/** One step of the search: the cheapest way on from column `from`. */
function cheapest(
  s: State,
  from: number,
  least: number[],
  came: number[],
  done: boolean[],
): { readonly column: number; readonly delta: number } {
  const row = s.held[from] ?? 0;
  let column = 0;
  let delta = Infinity;
  for (let j = 1; j < s.v.length; j += 1) {
    if (done[j]) continue;
    const reduced = (s.cost[row - 1]?.[j - 1] ?? NEVER) - (s.u[row] ?? 0) - (s.v[j] ?? 0);
    if (reduced < (least[j] ?? Infinity)) {
      least[j] = reduced;
      came[j] = from;
    }
    if ((least[j] ?? Infinity) < delta) {
      delta = least[j] ?? Infinity;
      column = j;
    }
  }
  return { column, delta };
}

/** Gives row `row` a column, moving the rows before it as needed. */
function place(s: State, row: number): void {
  const columns = s.v.length;
  const least = new Array<number>(columns).fill(Infinity);
  const came = new Array<number>(columns).fill(0);
  const done = new Array<boolean>(columns).fill(false);
  s.held[0] = row;
  let at = 0;
  do {
    done[at] = true;
    const { column, delta } = cheapest(s, at, least, came, done);
    for (let j = 0; j < columns; j += 1) {
      if (done[j]) {
        const holder = s.held[j] ?? 0;
        s.u[holder] = (s.u[holder] ?? 0) + delta;
        s.v[j] = (s.v[j] ?? 0) - delta;
      } else least[j] = (least[j] ?? Infinity) - delta;
    }
    at = column;
  } while ((s.held[at] ?? 0) !== 0);
  while (at !== 0) {
    const before = came[at] ?? 0;
    s.held[at] = s.held[before] ?? 0;
    at = before;
  }
}

/** For each row the column it gets, total cost as low as it can be. Needs at least as
 * many columns as rows. */
export function assign(cost: readonly (readonly number[])[]): number[] {
  const rows = cost.length;
  const columns = cost[0]?.length ?? 0;
  const s: State = {
    cost,
    u: new Array<number>(rows + 1).fill(0),
    v: new Array<number>(columns + 1).fill(0),
    held: new Array<number>(columns + 1).fill(0),
  };
  for (let row = 1; row <= rows; row += 1) place(s, row);
  const given = new Array<number>(rows).fill(-1);
  for (let j = 1; j <= columns; j += 1) {
    const row = s.held[j] ?? 0;
    if (row > 0) given[row - 1] = j - 1;
  }
  return given;
}

/** The best club for each of `weeks`, none of them in `used`. A week nobody can fill is
 * left out. */
export function bestPlan(
  chances: Chances,
  weeks: readonly number[],
  used: ReadonlySet<string>,
): Picks {
  const clubs = [...chances.keys()].filter((team) => !used.has(team)).sort();
  if (weeks.length === 0) return new Map();
  const cost = weeks.map((week) => [
    ...clubs.map((team) => {
      const chance = chances.get(team)?.get(week);
      return chance === undefined ? NEVER : -Math.log(Math.max(chance, 1e-6));
    }),
    ...weeks.map(() => NOBODY),
  ]);
  const plan = new Map<number, string>();
  assign(cost).forEach((column, row) => {
    const team = clubs[column];
    const week = weeks[row];
    if (team !== undefined && week !== undefined && chances.get(team)?.has(week)) {
      plan.set(week, team);
    }
  });
  return plan;
}

export const WEEKS = 18;

const weeksFrom = (from: number): number[] =>
  Array.from({ length: Math.max(0, WEEKS - from + 1) }, (_, i) => from + i);

/** Your picks, with every empty week from `week` on filled as well as it can be. */
export function fillPlan(chances: Chances, picks: Picks, week: number): Picks {
  const open = weeksFrom(week).filter((w) => !picks.has(w));
  const rest = bestPlan(chances, open, new Set(picks.values()));
  return new Map([...picks, ...rest]);
}

export interface Choice {
  readonly team: string;
  readonly chance: number;
  /** The first later week he has `GOOD` or better; null: none. */
  readonly nextGood: number | null;
}

export const GOOD = 0.7;

export function nextGood(chances: Chances, team: string, after: number): number | null {
  return weeksFrom(after + 1).find((w) => (chances.get(team)?.get(w) ?? 0) >= GOOD) ?? null;
}

const worth = (chances: Chances, plan: Picks): number =>
  [...plan].reduce((sum, [week, team]) => sum + Math.log(chances.get(team)?.get(week) ?? 1e-6), 0);

/** The `count` picks for `week` that leave the best season behind them: its own chance
 * times the best that can still be had later, with that club gone. Clubs used before
 * `week` are out. */
export function bestChoices(chances: Chances, picks: Picks, week: number, count = 3): Choice[] {
  const used = new Set([...picks].filter(([w]) => w < week).map(([, team]) => team));
  const later = weeksFrom(week + 1);
  const scored = [...chances.keys()].sort().flatMap((team) => {
    const chance = chances.get(team)?.get(week);
    if (chance === undefined || used.has(team)) return [];
    const rest = bestPlan(chances, later, new Set([...used, team]));
    // A week left empty costs more than any pick: compare the weeks filled first.
    return [{ team, chance, filled: rest.size, value: Math.log(chance) + worth(chances, rest) }];
  });
  scored.sort((a, b) => b.filled - a.filled || b.value - a.value);
  return scored
    .slice(0, count)
    .map(({ team, chance }) => ({ team, chance, nextGood: nextGood(chances, team, week) }));
}

/** The chance every pick from `week` on wins; null with no pick there. */
export function throughChance(chances: Chances, picks: Picks, week: number): number | null {
  const ahead = [...picks].filter(([w, team]) => w >= week && chances.get(team)?.has(w));
  return ahead.length === 0 ? null : Math.exp(worth(chances, new Map(ahead)));
}
