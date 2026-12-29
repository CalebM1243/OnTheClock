/** What a row of "Who is hurt" says. */
import type { HurtOut, HurtPlayerOut } from "../core/api.gen";
import { statusWords } from "../core/injury-status";
import { agoWords } from "../player/latest";
import { kickoffHeading } from "./nfl-words";

export const NOBODY = "Nobody on a team in your league is hurt, and no free player worth a spot.";

/** The site's own tag where we have one; else the league site's word as it came. */
export const tagOf = (player: HurtPlayerOut): string =>
  statusWords(player.injury)?.tag ?? player.injury;

/** A starter of yours who will not play this week: the one thing to act on. */
export function outStarter(player: HurtPlayerOut): boolean {
  const cannot = ["IR", "PUP", "Out", "Suspended", "Doubtful", "NA", "DNR"];
  return player.starter && !player.played && cannot.includes(tagOf(player));
}

/** When his game is, or that there is none left this week. */
export function whenWords(player: HurtPlayerOut, now: number): string | null {
  if (player.played) return "Played";
  if (player.bye) return "Bye";
  if (player.kickoff === null) return null;
  return Date.parse(player.kickoff) <= now
    ? "Game has started"
    : `Kicks off ${kickoffHeading(player.kickoff)}`;
}

export function handcuffWords(player: HurtPlayerOut): string | null {
  const backup = player.handcuff;
  if (backup === null) return null;
  const has =
    backup.status === "yours"
      ? "yours"
      : backup.status === "free"
        ? "free"
        : (backup.owner ?? "taken");
  return `Backup: ${backup.name} (${has})`;
}

/** How old what is shown is; a list read at different times says both. */
export function ageWords(found: HurtOut, now: number): string {
  const parts: string[] = [];
  const espn = agoWords(found.espnReadAt, now);
  if (espn !== null) parts.push(`ESPN league read ${espn}.`);
  const read = agoWords(found.readAt, now);
  if (read !== null) parts.push(`Statuses read ${read}.`);
  parts.push("A change since then may not show.");
  return parts.join(" ");
}
