/** Whose a kept answer (last-answer.ts) is: nothing kept is shown to another key or account. */
import type { TextStore } from "../dashboard/remembered";
import { accountMark, probeAccount } from "../site/account-probe";
import { seenMark } from "./choice";
import type { AnswerId } from "./last-answer";
import type { Platform } from "./load";

/** Whose answers they are: `username` is the Sleeper one, `null` on ESPN. */
export interface Whose {
  readonly storage: TextStore;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
}

/** What the answer is kept under, or `null` when it may not be kept. */
export function answerId(whose: Whose, what: string): AnswerId | null {
  // A Google sign-in has no key here: until the server says whose session it is, nothing
  // kept is shown, so the next person on this browser never sees the last one's league.
  const who = whose.token !== "" ? seenMark(whose.token) : accountMark();
  if (who === null) return null;
  const { platform, leagueId: league, username } = whose;
  return { what, platform, league, username, who };
}

/** Settles once the server has said whose session it is; `null` when that is known. */
export function ownerKnown(whose: Whose): Promise<unknown> | null {
  return whose.token !== "" || accountMark() !== null ? null : probeAccount();
}
