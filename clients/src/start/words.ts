/** What the answer says, in words. */
import type { StartPlayer } from "./load";

/** A difference under this many points is no difference to act on. */
const CLOSE = 1;

export const WHY: Readonly<Record<NonNullable<StartPlayer["why"]>, string>> = {
  unknown: "We don't know this player",
  bye: "On a bye this week",
  started: "His game has started",
  out: "Ruled out",
  none: "No projection this week",
};

/** The number to compare by. */
export const expected = (p: StartPlayer): number => p.counted ?? p.projected ?? 0;

export interface Verdict {
  readonly headline: string;
  readonly detail: string;
}

const nameOf = (p: StartPlayer): string => p.name ?? "that player";

/** `players` as the server orders them: those who can start first, best first. */
export function verdict(players: readonly StartPlayer[]): Verdict {
  const [best, second] = players.filter((p) => p.why === null);
  if (best === undefined) {
    return { headline: "Nobody here can be started this week.", detail: "" };
  }
  const points = `${expected(best).toFixed(1)} expected`;
  if (second === undefined) {
    return {
      headline: `Start ${nameOf(best)}.`,
      detail: `${points}. Nobody else here can be started.`,
    };
  }
  // From the numbers as shown, so the sum on the page is right.
  const more = Number(expected(best).toFixed(1)) - Number(expected(second).toFixed(1));
  const by = Math.abs(more).toFixed(1);
  if (Number(by) < CLOSE) {
    return {
      headline: `Too close to call: ${by} points.`,
      detail: `${nameOf(best)} is at ${expected(best).toFixed(1)}, ${nameOf(second)} at ${expected(second).toFixed(1)}.`,
    };
  }
  return {
    headline: `Start ${nameOf(best)}.`,
    detail: `${points}, ${by} more than ${nameOf(second)}.`,
  };
}

/** "vs KC, Sun 12:00 PM": who and when; "" where the schedule doesn't say. */
export function gameLine(p: StartPlayer, when: (iso: string) => string): string {
  const who = p.opponent === null ? "" : `${p.home === false ? "at" : "vs"} ${p.opponent}`;
  const time = p.kickoff === null ? "" : when(p.kickoff);
  return [who, time].filter((part) => part !== "").join(", ");
}
