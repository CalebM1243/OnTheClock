/** The waiver results in words (issue #2203). A report: nothing here says what to bid. */
import type { ClaimedOut, ClaimsNightOut, OtherBidOut } from "../core/api.gen";
import { teamLabel } from "./names";

export function teamName(night: ClaimsNightOut, team: number): string {
  const name = teamLabel(night.teamNames, team);
  return team === night.myTeam ? `${name} (you)` : name;
}

/** "Mud Hens got him for $27", or that nobody did. */
export function wonText(night: ClaimsNightOut, claimed: ClaimedOut): string {
  if (claimed.winner === null) return "Nobody got him";
  const paid = claimed.bid === null ? "" : ` for $${claimed.bid}`;
  return `${teamName(night, claimed.winner)} got him${paid}`;
}

/** A claim that didn't get him: the team, its bid, and why when the bid doesn't say it. */
export function otherText(night: ClaimsNightOut, other: OtherBidOut): string {
  const name = teamName(night, other.team);
  const bid = other.bid === null ? name : `${name}: $${other.bid}`;
  if (other.reason === "order") {
    return other.bid === null
      ? `${bid}, later in line`
      : `${bid}, same bid, the order in line decided`;
  }
  if (other.reason !== "other") return bid;
  return `${bid}. ${other.note ?? "The claim didn't go through."}`;
}

export interface Highlight {
  readonly title: string;
  readonly claimed: ClaimedOut;
  readonly words: string;
}

const claimers = (c: ClaimedOut): number => c.others.length + (c.winner === null ? 0 : 1);

/** The first of the list with the most of `of`, if any has more than `least`. */
function most(
  all: readonly ClaimedOut[],
  of: (c: ClaimedOut) => number,
  least: number,
): ClaimedOut | undefined {
  let best: ClaimedOut | undefined;
  for (const claimed of all) {
    if (of(claimed) > (best === undefined ? least : of(best))) best = claimed;
  }
  return best;
}

/** The week's largest bid, and the player most teams wanted when two or more did. */
export function highlights(night: ClaimsNightOut): readonly Highlight[] {
  const all = night.runs.flatMap((run) => run.players);
  const found: Highlight[] = [];
  const dearest = most(all, (c) => c.bid ?? 0, 0);
  if (dearest !== undefined) {
    found.push({ title: "Largest bid", claimed: dearest, words: wonText(night, dearest) });
  }
  const wanted = most(all, claimers, 1);
  if (wanted !== undefined) {
    const words = `${claimers(wanted)} teams wanted him. ${wonText(night, wanted)}.`;
    found.push({ title: "Most wanted", claimed: wanted, words });
  }
  return found;
}

/** "Wednesday, Sep 16": when a run went through, in the reader's own time. */
export function runDay(ranAt: string): string {
  return new Date(ranAt).toLocaleDateString("en-US", {
    weekday: "long",
    month: "short",
    day: "numeric",
  });
}
