/**
 * Keeping the person on THEIR team when the draft order changes.
 *
 * A team is chosen as a board column, but the column is only a place: a commissioner
 * can reshuffle the order after the choice is made. So the manager in the chosen
 * column is remembered beside it, and each live board is checked: when that manager
 * sits in another column now, the panel follows them there. Shared by the extension
 * panel and the phone page.
 */
import type { DraftContext } from "./api.gen";
import { pickLabel, slotsByManager } from "./format";

export type SeatCheck =
  /** Nothing to do (no order yet, or the team is where it was). */
  | { readonly kind: "same" }
  /** The manager in `slot` is now known: remember them beside the column. */
  | { readonly kind: "learn"; readonly managerId: string }
  /** The manager moved: follow them to `slot` and tell the person once. */
  | { readonly kind: "move"; readonly slot: number; readonly notice: string }
  /** The manager is no longer in the draft: ask for the team again. */
  | { readonly kind: "gone"; readonly notice: string };

/** What the person is told once their column has changed. */
export function movedNotice(slot: number, teams: number, auction: boolean): string {
  if (auction) return `The draft order changed: your team is now number ${slot}.`;
  const first = pickLabel(slot, Math.max(teams, slot));
  return `The draft order changed: your first pick is now ${first}.`;
}

/** Compare the board with the team held: `managerId` is the manager remembered for
 * the column `slot` (null: not known yet). */
export function checkSeat(
  context: DraftContext,
  managerId: string | null,
  slot: number,
): SeatCheck {
  const columns = slotsByManager(context);
  // No order placed yet: nothing says where anyone sits.
  if (columns.size === 0) return { kind: "same" };
  if (managerId === null) {
    const held = context.slotToManagerId[String(slot)];
    return held === undefined ? { kind: "same" } : { kind: "learn", managerId: held };
  }
  const now = columns.get(managerId);
  if (now === undefined) {
    return {
      kind: "gone",
      notice: "Your team is no longer in this draft. Choose your team again.",
    };
  }
  if (now === slot) return { kind: "same" };
  return {
    kind: "move",
    slot: now,
    notice: movedNotice(now, context.settings.teams, context.settings.draftType === "auction"),
  };
}
