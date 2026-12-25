import type { RosterRequirements } from "./api.gen";

/** Whether a league with these spots drafts the position: K and DEF only with a spot. */
export const drafted = (slots: RosterRequirements["slots"], position: string | null): boolean =>
  (position !== "K" && position !== "DEF") || (slots[position] ?? 0) > 0;
