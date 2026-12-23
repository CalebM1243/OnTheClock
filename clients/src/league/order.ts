import type { WaiverMove } from "../core/api.gen";

/**
 * The line under a pickup that only makes sense after one above it (issue #941), or "".
 * The server sends `after` (the players the move depends on) and `dropStarts` (the player
 * dropped is in this week's best lineup). An older server sends neither: no line.
 */
export function orderText(move: Pick<WaiverMove, "after" | "drop" | "dropStarts">): string {
  const after = (move as { readonly after?: WaiverMove["after"] }).after;
  if (after === undefined || after.length === 0) return "";
  const names = after.map((player) => player.name);
  const list =
    names.length === 1
      ? names[0]
      : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  const text = `Only after you get ${list}`;
  const dropped =
    (move as { readonly dropStarts?: boolean }).dropStarts === true ? move.drop : null;
  return dropped ? `${text}: until then you need ${dropped.name}.` : `${text}.`;
}
