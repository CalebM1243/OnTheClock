/** "Your league" as the practice routes take it: the settings, brought inside what the
 * server accepts, and a line for whatever a practice draft does not use. */
import { benchOf, flexOf, hasKicker, lineupOf, type LeagueSetup } from "../site/league-setup";
import { DEFAULT_SETTINGS, type PracticeSettings } from "./load";

/** The practice route's limits (`PracticeSettings` in backend/.../practice/league.py; a
 * test reads them from there). */
export const LIMITS = {
  bench: 20,
  flex: 3,
  budget: [50, 1000],
  tePremium: 2,
} as const;

/** The starters every practice team has whatever the league starts (`roster_for`). */
const FIXED = { RB: 2, WR: 2, TE: 1, DEF: 1 } as const;

const clamp = (n: number, low: number, high: number): number => Math.min(high, Math.max(low, n));

/** The league's settings as the practice routes take them: the draft spot 0 (not known)
 * is "Random", the budget is only sent for an auction, and what is past a limit is the limit. */
export function settingsFromSetup(setup: LeagueSetup): PracticeSettings {
  return {
    teams: setup.teams,
    lineup: lineupOf(setup.slots),
    scoring: setup.scoring,
    bench: Math.min(benchOf(setup.slots), LIMITS.bench),
    flex: Math.min(flexOf(setup.slots), LIMITS.flex),
    kicker: hasKicker(setup.slots),
    tePremium: Math.min(setup.tePremium, LIMITS.tePremium),
    slot: setup.slot === 0 ? null : setup.slot,
    draftType: setup.auction ? "auction" : "snake",
    budget: setup.auction
      ? clamp(setup.budget, LIMITS.budget[0], LIMITS.budget[1])
      : DEFAULT_SETTINGS.budget,
  };
}

/** What a practice draft changes about this league's numbers, for a line under the bar
 * (empty when it changes nothing). */
export function fitNotes(setup: LeagueSetup): readonly string[] {
  const notes: string[] = [];
  const bench = benchOf(setup.slots);
  if (bench > LIMITS.bench) notes.push(`${LIMITS.bench} bench spots (yours has ${bench})`);
  const flex = flexOf(setup.slots);
  if (flex > LIMITS.flex) notes.push(`${LIMITS.flex} flex spots (yours has ${flex})`);
  if (setup.auction && setup.budget < LIMITS.budget[0]) notes.push(`a $${LIMITS.budget[0]} budget`);
  if (setup.auction && setup.budget > LIMITS.budget[1]) notes.push(`a $${LIMITS.budget[1]} budget`);
  const off = (Object.keys(FIXED) as (keyof typeof FIXED)[]).some(
    (slot) => (setup.slots[slot] ?? 0) !== FIXED[slot],
  );
  if (off) notes.push("2 RB, 2 WR, 1 TE and 1 DEF to start, whatever your league starts");
  if (setup.passTd === 6) notes.push("4-point passing touchdowns");
  return notes;
}
