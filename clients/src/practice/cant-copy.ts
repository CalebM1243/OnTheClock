/**
 * A league no practice draft can copy (#1566): what to say in place of an error, and the
 * draft offered instead, with the league's scoring and a size that works.
 */
import { canPractice, FEWEST, MOST, offeredTeams } from "../site/can-practice";
import type { PracticeSettings } from "./load";

export interface CantCopy {
  readonly words: string;
  /** The offered draft's size. */
  readonly teams: number;
}

export const NO_DEFENDERS =
  "Your league starts defensive players, and we don't rate them. Practice leaves them out.";

/** `dynasty`: the server refused it as one, or it is known to be one (never read from the
 * server's words, which change). `teams`: how many it has, when read;
 * `own`: the size in "Your league", when that is this league; `defenders`: its starting spots
 * for individual defenders, which no practice draft has (#1126). */
export function cantCopy(
  dynasty: boolean,
  teams: number | undefined,
  own: number | undefined,
  defenders = 0,
): CantCopy | null {
  if (dynasty) {
    return { words: "Practice can't copy a dynasty league yet.", teams: offeredTeams(own ?? 12) };
  }
  if (defenders > 0) return { words: NO_DEFENDERS, teams: offeredTeams(teams ?? own ?? 12) };
  if (teams === undefined || canPractice({ teams })) return null;
  return {
    words: `Practice takes ${FEWEST} to ${MOST} teams. Yours has ${teams}.`,
    teams: offeredTeams(teams),
  };
}

/** The draft the button starts: the league's settings at `teams`, the computer picking
 * unless every pick is entered by hand (from a spot the offered size has). */
export function offeredDraft(
  settings: PracticeSettings,
  teams: number,
  byHand: boolean,
): PracticeSettings {
  const { slot } = settings;
  if (byHand) {
    const from = Math.min(slot ?? 1, teams);
    return { ...settings, mode: "byHand", draftType: "snake", teams, slot: from };
  }
  return { ...settings, teams, slot: slot !== null && slot <= teams ? slot : null };
}
