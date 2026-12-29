/**
 * The end of the person's own draft, while others may still be picking: their team is full
 * and they have no pick left, so the advice tab shows the team instead of an empty page.
 * With spots open and no pick left (picks traded away) it says so instead. Both are worked
 * out from the board alone, so an undone pick brings the advice back by itself.
 */
import { rookieDraft } from "./rookie";
import type { DraftSnapshot, TeamState } from "./api.gen";

export type OwnDraftEnd =
  | { readonly kind: "full" }
  /** `open` is null where the draft was never meant to fill the team (a rookie draft). */
  | { readonly kind: "short"; readonly open: number | null };

/** Picks still to come in a snake draft; null in an auction or with the rounds unknown.
 * The server's count leaves out picks held for keepers who aren't on the board yet. */
export function picksToGo(snapshot: DraftSnapshot): number | null {
  const { teams, rounds, draftType } = snapshot.context.settings;
  if (draftType === "auction" || !(teams * rounds > 0)) return null;
  return snapshot.picksLeft ?? Math.max(teams * rounds - snapshot.picksMade, 0);
}

/** Every pick is made (every player sold), whether or not the platform says so yet. */
export function allPicksIn(snapshot: DraftSnapshot): boolean {
  if (snapshot.status === "complete") return true;
  if (snapshot.status === "pre_draft" || snapshot.onTheClock !== null) return false;
  if (snapshot.context.settings.draftType === "auction") {
    return snapshot.teams.length > 0 && snapshot.teams.every((team) => team.rosterSpotsLeft === 0);
  }
  return picksToGo(snapshot) === 0;
}

/** Whether the person is done drafting, and how; null while they still have something to
 * do (or their team or their turns aren't known). */
export function ownDraftEnd(snapshot: DraftSnapshot, managerId: string): OwnDraftEnd | null {
  if (snapshot.status === "pre_draft") return null;
  const team = snapshot.teams.find((candidate) => candidate.managerId === managerId);
  if (team === undefined || team.entries.length === 0) return null;
  const open = team.rosterSpotsLeft;
  const over = allPicksIn(snapshot);
  if (snapshot.context.settings.draftType === "auction") {
    if (open === 0) return { kind: "full" };
    return over && snapshot.status !== "complete" ? { kind: "short", open } : null;
  }
  // Without a pick order nobody's turns are known: only the end of the draft says so.
  const ordered = Object.keys(snapshot.context.slotToManagerId).length > 0;
  const turn = snapshot.turns.find((candidate) => candidate.managerId === managerId);
  const noPick = over || (ordered && turn !== undefined && turn.nextPickNo === null);
  if (!noPick) return null;
  return noPickLeft(snapshot, team);
}

/** How a team with no pick left stands. */
function noPickLeft(snapshot: DraftSnapshot, team: TeamState): OwnDraftEnd | null {
  const open = team.rosterSpotsLeft;
  // A rookie draft never fills a roster: with its picks made, the person is done (#1577).
  if (open === 0 || rookieDraft(snapshot.context)) return { kind: "full" };
  // A draft the platform has closed says so itself: nothing to add about open spots.
  if (snapshot.status === "complete") return null;
  const fillsTeam = snapshot.context.settings.rounds >= team.entries.length + open;
  return { kind: "short", open: fillsTeam ? open : null };
}

/** Where the draft report stands: not in yet, in, or not coming. */
export type GradeState = "waiting" | "ready" | "none";

/** The line under "That's your team"; null when there is nothing true to add. */
export function gradeLine(snapshot: DraftSnapshot, grade: GradeState): string | null {
  if (grade === "ready") return "Your grade is in the Report tab.";
  // With every pick in, the clock says the grade is being worked out: once is enough.
  if (grade === "none" || allPicksIn(snapshot)) return null;
  if (snapshot.context.settings.draftType === "auction") {
    return "Your grade comes when the last player is sold.";
  }
  const left = picksToGo(snapshot);
  const rest = left === null ? "" : ` ${left} ${left === 1 ? "pick" : "picks"} to go.`;
  return `Your grade comes when the last pick is in.${rest}`;
}

/** The whole line under "That's your team": in an auction, what the money came to and then
 * when the grade comes. */
export function teamLine(
  snapshot: DraftSnapshot,
  managerId: string,
  grade: GradeState,
): string | null {
  const team = snapshot.teams.find((candidate) => candidate.managerId === managerId);
  const left = snapshot.context.settings.draftType === "auction" ? team?.budgetLeft : null;
  const money =
    left === null || left === undefined
      ? null
      : left === 0
        ? "You spent all your money."
        : `You finished with $${left} unspent.`;
  const words = [money, gradeLine(snapshot, grade)].filter((part) => part !== null);
  return words.length === 0 ? null : words.join(" ");
}

/** What is said instead of advice to someone with spots open and no pick left. */
export function shortWords(open: number | null, bestBall: boolean): string {
  if (open === null) return "You have no picks left in this draft.";
  const spots = open === 1 ? "1 spot is open" : `${open} spots are open`;
  const fill = `: fill ${open === 1 ? "it" : "them"} from free agents after the draft`;
  return `You have no picks left. ${spots}${bestBall ? "" : fill}.`;
}
