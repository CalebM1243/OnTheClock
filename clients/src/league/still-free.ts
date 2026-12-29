/**
 * Who is free and still plays this week (issue #2571): the line under a spot nobody on
 * the bench fits, and the way from it to the Waivers list of that position. It names who
 * is free, never whom to take: no gain, no "Suggested". Built on the free players' list.
 */
import type { FreePlayerOut, FreePlayersAnswer, WaiverAdvice } from "../core/api.gen";
import { slotTakes } from "./cover";
import type { FreePosition } from "./free-load";
import { dayAndTime } from "./move-row";

/** A spot one position fills asks for that position's list; a flex, for a few of each. */
const WORDS: Readonly<Record<string, readonly [FreePosition | null, string, string]>> = {
  QB: ["QB", "quarterback", "quarterbacks"],
  RB: ["RB", "running back", "running backs"],
  WR: ["WR", "wide receiver", "wide receivers"],
  TE: ["TE", "tight end", "tight ends"],
  K: ["K", "kicker", "kickers"],
  DEF: ["DEF", "defense", "defenses"],
  FLEX: [null, "flex player", "players"],
  WRRB_FLEX: [null, "flex player", "players"],
  REC_FLEX: [null, "flex player", "players"],
  SUPER_FLEX: [null, "flex player", "players"],
};

/** The list to read for a lineup spot; `undefined` for a spot the list can't fill. */
export function slotPosition(slot: string): FreePosition | null | undefined {
  return WORDS[slot]?.[0];
}

export interface StillFreeLine {
  readonly text: string;
  readonly link: string;
  /** The free player the text names, or `null` when there is none. */
  readonly best: FreePlayerOut | null;
}

/** Whether a league has the line at all: not where the team sets no lineup or adds are
 * off, nor in a guillotine league, nor on Yahoo (which has no free players' list). */
export function hasStillFree(advice: WaiverAdvice | null, platform: string): boolean {
  return (
    advice !== null &&
    platform !== "yahoo" &&
    advice.bestBall !== true &&
    advice.addsOff !== true &&
    !advice.guillotine
  );
}

/** What to say for `slot`, or `null` outside the week's games. A player on waivers can't
 * play this week, so only one who can be added now is named. */
export function stillFreeLine(answer: FreePlayersAnswer, slot: string): StillFreeLine | null {
  const words = WORDS[slot];
  if (!answer.inPlay || words === undefined) return null;
  const [, one, many] = words;
  const link = `See free ${many}`;
  const best = answer.players
    .filter(
      (row) =>
        row.state === "ahead" &&
        row.addable === "now" &&
        row.thisWeek > 0 &&
        slotTakes(slot, row.player.position),
    )
    .sort((a, b) => b.thisWeek - a.thisWeek)[0];
  return best === undefined
    ? { text: `No free ${one} still plays this week.`, link, best: null }
    : { text: `Free and still to play: ${named(best)}.`, link: `More free ${many}`, best };
}

function named(row: FreePlayerOut): string {
  const { name, position, team } = row.player;
  const where = [position, team].filter((part) => part !== null).join(", ");
  const when = row.kickoff === null ? "" : `, ${dayAndTime(row.kickoff)}`;
  return `${name} (${where})${when}`;
}

/** The position the Waivers list is asked to open at, until the list takes it. */
let asked: { readonly position: FreePosition | null } | null = null;

export function askFree(position: FreePosition | null): void {
  asked = { position };
}

export function takeAsked(): { readonly position: FreePosition | null } | null {
  const found = asked;
  asked = null;
  return found;
}
