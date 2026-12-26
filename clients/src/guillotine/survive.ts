/**
 * The chance a guillotine (Knockout) team is the week's lowest score, from four numbers
 * (#1379). A port of `out_chances` in `backend/src/ontheclock/lineups/survive.py`, kept
 * to it by the shared cases in `backend/tests/fixtures/guillotine_cases.json`. Each
 * team's score is a bell curve of the typical spread; a team is lowest when every other
 * one beats it. Nothing is random and nothing is sent anywhere.
 */

/** A team's usual week-to-week variance (a spread of 20.9 points). */
export const TEAM_VARIANCE = 435.4;
export const MIN_TEAMS = 2;
export const MAX_TEAMS = 32;
export const MAX_POINTS = 500;
const DRAWS = 4000;
const SPREAD = Math.sqrt(TEAM_VARIANCE);

/** The standard bell curve's chance of a value below `x` (error under 2e-7). */
export function normalBelow(x: number): number {
  const z = Math.abs(x) / Math.SQRT2;
  const t = 1 / (1 + 0.5 * z);
  const tail =
    t *
    Math.exp(
      -z * z -
        1.26551223 +
        t *
          (1.00002368 +
            t *
              (0.37409196 +
                t *
                  (0.09678418 +
                    t *
                      (-0.18628806 +
                        t *
                          (0.27886807 +
                            t *
                              (-1.13520398 +
                                t * (1.48851587 + t * (-0.82215223 + t * 0.17087277)))))))),
    );
  return x >= 0 ? 1 - tail / 2 : tail / 2;
}

/** The value the standard bell curve is below with chance `p`, `0 < p < 1` (Acklam). */
export function normalValue(p: number): number {
  if (p > 0.5) return -normalValue(1 - p);
  if (p < 0.02425) {
    const q = Math.sqrt(-2 * Math.log(p));
    return (
      (((((-7.784894002430293e-3 * q - 3.223964580411365e-1) * q - 2.400758277161838) * q -
        2.549732539343734) *
        q +
        4.374664141464968) *
        q +
        2.938163982698783) /
      ((((7.784695709041462e-3 * q + 3.224671290700398e-1) * q + 2.445134137142996) * q +
        3.754408661907416) *
        q +
        1)
    );
  }
  const q = p - 0.5;
  const r = q * q;
  return (
    ((((((-3.969683028665376e1 * r + 2.209460984245205e2) * r - 2.759285104469687e2) * r +
      1.38357751867269e2) *
      r -
      3.066479806614716e1) *
      r +
      2.506628277459239) *
      q) /
    (((((-5.447609879822406e1 * r + 1.615858368580409e2) * r - 1.556989798598866e2) * r +
      6.680131188771972e1) *
      r -
      1.328068155288572e1) *
      r +
      1)
  );
}

let points: Float64Array | null = null;
/** Evenly likely points of a standard bell curve, made once. */
function draws(): Float64Array {
  points ??= Float64Array.from({ length: DRAWS }, (_, i) => normalValue((i + 0.5) / DRAWS));
  return points;
}

/** The chance that the team projected `mine` scores lowest against `rivals`. */
export function outChance(mine: number, rivals: readonly number[]): number {
  if (rivals.length === 0) return 0;
  // Rivals with the same projection are worked out once and raised to their number.
  const alike = new Map<number, number>();
  for (const mean of rivals) alike.set(mean, (alike.get(mean) ?? 0) + 1);
  let total = 0;
  for (const z of draws()) {
    const score = mine + SPREAD * z;
    let chance = 1;
    for (const [mean, n] of alike) chance *= normalBelow((mean - score) / SPREAD) ** n;
    total += chance;
  }
  return total / DRAWS;
}

/** What the four fields say. */
export interface Week {
  readonly teams: number;
  readonly mine: number;
  /** The league average, the person's own team included. */
  readonly average: number;
  /** The lowest projection among the other teams. */
  readonly lowest: number;
}

export type Answer =
  | {
      readonly ok: true;
      /** The chance of going out. */
      readonly out: number;
      /** The same for a team in a league where everyone is equal. */
      readonly usual: number;
    }
  | { readonly ok: false; readonly why: string };

/** Room for typed decimals that don't divide evenly. */
const SLACK = 0.05;

/** The other teams' projections: one at `lowest`, the rest sharing what is left so that
 * the league average holds. With two teams the other one is `lowest`. */
export function rivalsOf(week: Week): readonly number[] {
  const { teams, mine, average, lowest } = week;
  if (teams <= 2) return [lowest];
  const rest = (average * teams - mine - lowest) / (teams - 2);
  return [lowest, ...Array<number>(teams - 2).fill(rest)];
}

/** The answer, or a plain sentence saying why there is none. */
export function survival(week: Week): Answer {
  const { teams, mine, average, lowest } = week;
  if (!Number.isInteger(teams) || teams < MIN_TEAMS || teams > MAX_TEAMS) {
    return { ok: false, why: `Teams left is a whole number from ${MIN_TEAMS} to ${MAX_TEAMS}.` };
  }
  const fine = (n: number): boolean => Number.isFinite(n) && n >= 0 && n <= MAX_POINTS;
  if (![mine, average, lowest].every(fine)) {
    return { ok: false, why: `Fill in all three projections, from 0 to ${MAX_POINTS} points.` };
  }
  const rivals = rivalsOf(week);
  const rest = rivals[1];
  if (rest !== undefined && rest < lowest - SLACK) {
    return {
      ok: false,
      why: "Those numbers can't all be true: with that average, some other team would be below the lowest one.",
    };
  }
  return { ok: true, out: outChance(mine, rivals), usual: 1 / teams };
}

/** A chance as the page says it: whole percentages, never 0% or 100%. */
export function percent(chance: number): string {
  if (chance < 0.01) return "under 1%";
  if (chance > 0.99) return "over 99%";
  // A tie such as one team in eight (12.5%) rounds up, whatever the last decimals say.
  return `${Math.round(chance * 100 + 0.001)}%`;
}
