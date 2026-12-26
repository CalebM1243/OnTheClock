/** "Your league" as the practice routes take it: the settings, brought inside what the
 * server accepts, and a line for whatever a practice draft does not use. */
import type { Slots } from "../cheatsheet/settings";
import { benchOf, flexOf, hasKicker, lineupOf, type LeagueSetup } from "../site/league-setup";
import { DEFAULT_SETTINGS, type PracticeSettings } from "./load";

/** The practice route's limits (`PracticeSettings` in backend/.../practice/league.py; a
 * test reads them from there). */
export const LIMITS = {
  bench: 20,
  flex: 3,
  rounds: 36,
  budget: [50, 1000],
  tePremium: 2,
} as const;

const clamp = (n: number, low: number, high: number): number => Math.min(high, Math.max(low, n));

/** The league's slots, with the bench cut to what the server takes: at most `LIMITS.bench`,
 * and no more than `LIMITS.rounds` slots in all. */
function slotsFor(slots: Slots): Slots {
  const starters = Object.entries(slots).reduce((n, [slot, c]) => (slot === "BN" ? n : n + c), 0);
  const bench = Math.min(benchOf(slots), LIMITS.bench, LIMITS.rounds - starters);
  const { BN: _old, ...rest } = slots;
  return bench > 0 ? { ...rest, BN: bench } : rest;
}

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
    passTd: setup.passTd,
    slots: slotsFor(setup.slots),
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
  const sent = benchOf(slotsFor(setup.slots));
  if (bench > sent) notes.push(`${sent} bench spots (yours has ${bench})`);
  if (setup.auction && setup.budget < LIMITS.budget[0]) notes.push(`a $${LIMITS.budget[0]} budget`);
  if (setup.auction && setup.budget > LIMITS.budget[1]) notes.push(`a $${LIMITS.budget[1]} budget`);
  return notes;
}
