/** What a playoff week means for your team, in words (issue #1317): the round above the
 * score, and why a bye or a lost title run changes what the page asks of you. */
import type { LineupOut } from "../core/api.gen";

/** The heading over the lineup changes on a bye: they count for nothing this week. */
export const BYE_HEADING = "If you want to set it anyway";

export function onBye(lineup: LineupOut | null): boolean {
  return lineup?.playoffs?.state === "bye";
}

const ROUND_TITLES: Readonly<Partial<Record<string, string>>> = {
  final: "Title game",
  semifinals: "Semifinal",
  quarterfinals: "Quarterfinal",
};

/** "Semifinal", "Title game", "Playoffs, round 1". */
export function roundTitle(round: string): string {
  return ROUND_TITLES[round] ?? `Playoffs, ${round}`;
}

/** Where a bye takes you: the round after this one. */
function after(round: string): string {
  if (round === "quarterfinals") return "the semifinals";
  if (round === "semifinals") return "the final";
  return "the next round";
}

/** What stands behind the week in the card's title, and the sentence under it for a bye or
 * a team that is out. A game played after losing is not called a semifinal. */
export function playoffWords(
  lineup: LineupOut,
): { title: string | null; note: string | null } | null {
  const { playoffs } = lineup;
  if (!playoffs) return null;
  const { round, state } = playoffs;
  if (state === "bye") {
    return {
      title: "Bye week",
      note: `You're through to ${after(round)}. This week doesn't count for you.`,
    };
  }
  if (state === "out") {
    // One or the other: beside a score there is no room on a phone for both.
    return lineup.opponent === null
      ? { title: null, note: "Your title run is over." }
      : { title: "Consolation game", note: null };
  }
  return { title: roundTitle(round), note: null };
}

/** What a decided playoff week means, once it is won or lost: the title, second place, or
 * the round it leads to. `null`: a week like any other. */
export function roundResult(lineup: LineupOut, won: boolean): string | null {
  const { playoffs } = lineup;
  if (!playoffs || playoffs.state !== "in") return null;
  if (playoffs.round === "final") return won ? "You won the title." : "You finished second.";
  return won ? `You're through to ${after(playoffs.round)}.` : null;
}
