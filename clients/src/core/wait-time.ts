/** About how long until the person's turn (issue #2118), from how fast the last picks came.
 * Said short rather than long: whoever trusts too long a time comes back late. Pure but for
 * `steadied`, which keeps the words from changing under the eye. */
import type { DraftPick, DraftSnapshot } from "./api.gen";

/** Fewer picks to go than this and the count says it all. */
const FROM_PICKS = 3;
/** Fewer gaps between picks than this is no pace. */
const ENOUGH_GAPS = 5;
/** A clock longer than this is a slow draft: no minutes are said. */
const SLOW_CLOCK_SECONDS = 600;

/** When each pick was made, and whether that time is the platform's own. */
function timeOf(pick: DraftPick): { readonly at: number; readonly own: boolean } {
  return pick.pickedAt === null
    ? { at: Date.parse(pick.observedAt), own: false }
    : { at: Date.parse(pick.pickedAt), own: true };
}

/** Seconds between picks that followed one another, oldest first. A keeper's pick has no
 * gap, and a board read late gives many picks one time: those zeros are left out. */
function gapsOf(picks: readonly DraftPick[]): number[] {
  const gaps: number[] = [];
  let before: DraftPick | null = null;
  for (const pick of picks) {
    if (pick.isKeeper) continue;
    if (before !== null && pick.pickNo === before.pickNo + 1) {
      const [from, to] = [timeOf(before), timeOf(pick)];
      const seconds = (to.at - from.at) / 1000;
      if (seconds > 0 || (seconds === 0 && from.own && to.own)) gaps.push(seconds);
    }
    before = pick;
  }
  return gaps;
}

function middle(values: readonly number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const half = sorted.length >> 1;
  const high = sorted[half] ?? 0;
  return sorted.length % 2 === 1 ? high : ((sorted[half - 1] ?? 0) + high) / 2;
}

/** The steps a wait is said in, each with the seconds it starts at. */
const STEPS: readonly (readonly [number, string])[] = [
  [1200, "Over 20 minutes"],
  [900, "About 15 minutes"],
  [600, "About 10 minutes"],
  [300, "About 5 minutes"],
  [90, "About 2 minutes"],
  [0, "Under a minute"],
];

/** The wait in words, or null where none should be said. `before` is the picks made before
 * the person's next one, the one on the clock included. */
export function waitWords(snapshot: DraftSnapshot, before: number, nowMs: number): string | null {
  const timer = snapshot.context.settings.pickTimerSeconds;
  if (before < FROM_PICKS || snapshot.status !== "drafting") return null;
  if (timer !== null && timer > SLOW_CLOCK_SECONDS) return null;
  const upTo = snapshot.onTheClock?.pickNo ?? Number.POSITIVE_INFINITY;
  const made = snapshot.picks.filter((pick) => pick.pickNo < upTo);
  const gaps = gapsOf(made);
  if (gaps.length < ENOUGH_GAPS) return null;
  const pace = Math.min(middle(gaps.slice(-12)), middle(gaps.slice(-4)));
  const last = made.filter((pick) => !pick.isKeeper).at(-1);
  const gone = last === undefined ? 0 : (nowMs - timeOf(last).at) / 1000;
  const seconds = pace * (before - 1) + Math.max(0, pace - Math.max(0, gone));
  return STEPS.find(([from]) => seconds >= from)?.[1] ?? null;
}

/** Whether a clock's line starts with a wait, and so needs the room for two lines. */
export function saysWait(line: string): boolean {
  return STEPS.some(([, words]) => line.startsWith(words));
}

/** The words stand at least this long. */
const HOLD_MS = 20_000;
let held: { readonly turn: string; readonly words: string; readonly at: number } | null = null;

/** `words` for the wait for `turn`, or what was said for it in the last 20 seconds. */
export function steadied(turn: string, words: string | null, nowMs: number): string | null {
  if (words === null) return null;
  const age = held === null ? Infinity : nowMs - held.at;
  if (held !== null && held.turn === turn && age >= 0 && age < HOLD_MS) return held.words;
  if (held?.turn !== turn || held.words !== words) held = { turn, words, at: nowMs };
  return words;
}
