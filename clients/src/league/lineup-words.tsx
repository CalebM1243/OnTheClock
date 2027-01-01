/** What the Lineup tab says that This week and "Your leagues" say too. They load without the
 * tab (later-tabs.tsx), so nothing they use may come from ./Lineup. */
import type { JSX } from "preact";

import type { LineupLiveOut, LineupOut } from "../core/api.gen";
import type { Platform } from "./load";
import { dayAndTime } from "./move-row";

/** How long to wait before asking again when the rain forecast was still being read. */
export const RAIN_RETRY_MS = 4000;

/** "58%", never rounding a chance to a certain 0 or 100. */
export function chance(value: number): string {
  if (value > 0 && value < 0.01) return "under 1%";
  if (value < 1 && value > 0.99) return "over 99%";
  return `${Math.round(value * 100)}%`;
}

/** What the scores and the odds leave out when some games are newer than the last look at
 * the league on ESPN, and what to do about it; "" when nothing is missing. */
export function scoresMissing(live: LineupLiveOut | null | undefined): string {
  if (!live || (!live.unscored && !live.ended)) return "";
  const read = live.asOf === null ? "" : dayAndTime(live.asOf);
  return (
    `Games have ${live.unscored ? "started" : "ended"} since your league was last read on ESPN` +
    `${read === "" ? "" : ` (${read})`}, so ${live.unscored ? "their" : "their final"} scores ` +
    "aren't in these numbers. Open the league on ESPN on your computer to see them."
  );
}

/** ESPN's lineup is only as new as the extension's last read; `projectionsAt` is its time.
 * Without the set lineup (an old extension), no lineup was read to speak of. */
export function ReadAt(props: {
  readonly lineup: LineupOut;
  readonly platform: Platform | undefined;
}): JSX.Element | null {
  const { startersKnown, projectionsAt } = props.lineup;
  if (props.platform !== "espn" || !startersKnown || !projectionsAt) return null;
  const read = dayAndTime(projectionsAt);
  if (read === "") return null;
  return (
    <p class="otl-note">
      Your ESPN lineup as read {read}. Changed it since? Open the league on ESPN on your computer.
    </p>
  );
}
