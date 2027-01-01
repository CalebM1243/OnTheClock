/** The sentences over a curve: `back[i]` is the share back within `i + 1` weeks. */
import type { Group } from "../core/api.gen";

/** The first week by which `share` were back, or `null` within the weeks counted. */
export function weeksFor(back: readonly number[], share: number): number | null {
  const at = back.findIndex((found) => found >= share);
  return at < 0 ? null : at + 1;
}

const within = (weeks: number): string => (weeks === 1 ? "1 week" : `${weeks} weeks`);

/** "Of 316 players who missed a game with it, half were back within 2 weeks and 8 in 10
 * within 5." With too few to draw a curve, only how many. */
export function headline(group: Group, who: string): string {
  const counted = `${group.cases} ${who}`;
  if (!group.back) return `Only ${counted} missed a game with it: too few to say how long.`;
  const half = weeksFor(group.back, 0.5);
  const most = weeksFor(group.back, 0.8);
  const last = within(group.back.length);
  if (half === null) {
    return `Of ${counted} who missed a game with it, fewer than half were back within ${last}.`;
  }
  const rest =
    most === null ? `fewer than 8 in 10 within ${last}` : `8 in 10 within ${within(most)}`;
  return `Of ${counted} who missed a game with it, half were back within ${within(half)} and ${rest}.`;
}

/** How often those who came back sat out hurt again soon; `null` with nothing to say. */
export function again(group: Group): string | null {
  if (group.again === null || group.again === undefined) return null;
  const tens = Math.round(group.again * 10);
  const many = tens === 0 ? "Fewer than 1 in 10" : `${tens} in 10`;
  return `${many} who came back missed another game hurt within four weeks.`;
}
