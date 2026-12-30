/** When the NFL's playoffs are worth a card on a finished league's page, and its words. */
import type { NflPlayoffsOut, PlayoffGameOut } from "../core/api.gen";
import { openedOn, weekOf } from "./kickoff";
import { kickoffShort, stateParts } from "./nfl-words";

const DAY = 86_400_000;
/** Fantasy seasons end no sooner than the week before this one. */
const FROM_WEEK = 15;
/** Days from the opening Thursday to the last regular Sunday, and to the Super Bowl's. */
const LAST_SUNDAY = 17 * 7 + 3;
const SUPER_BOWL = 22 * 7 + 3;

/** From the last weeks of the season until the morning after the Super Bowl. */
export function isStillOn(now: number): boolean {
  return weekOf(now) >= FROM_WEEK && now < openedOn(now) + (SUPER_BOWL + 1) * DAY;
}

/** When the last regular-season games are played. */
export const lastSunday = (now: number): number => openedOn(now) + LAST_SUNDAY * DAY;

/** The games of the round that is played or next, by the date, so the card keeps their room
 * while they are read. A round is over on its Monday. */
export function gamesDue(now: number): number {
  const week = weekOf(now + 2 * DAY);
  return week < 19 ? 0 : ([6, 4, 2][week - 19] ?? 1);
}

const dayOf = (at: number, options: Intl.DateTimeFormatOptions): string =>
  new Intl.DateTimeFormat("en-US", options).format(at);

/** Before the clubs are known. */
export function beforeField(now: number): string {
  const last = lastSunday(now);
  if (now > last + DAY / 2) return "The bracket is set once the last scores are in.";
  const day = dayOf(last, { weekday: "long", month: "long", day: "numeric" });
  return `The bracket is set after the last regular-season games, on ${day}. The first round is the weekend after.`;
}

/** The round being played or next; `null` while no club is known, and once it is all over. */
export function roundNow(playoffs: NflPlayoffsOut): NflPlayoffsOut["rounds"][number] | null {
  return playoffs.status === "open" ? (playoffs.rounds[playoffs.current] ?? null) : null;
}

/** "Sat 3:30 PM · NBC", "Q3 4:12 · CBS", "Final". The weekday alone would say this week's:
 * a game further off has its date. */
export function gameState(game: PlayoffGameOut, now: number): string {
  const { now: said, channel } = stateParts(game);
  const at = game.kickoff === null ? Number.NaN : Date.parse(game.kickoff);
  const far = game.state === "before" && at - now > 6 * DAY;
  const date = far ? `${dayOf(at, { month: "short", day: "numeric" })}, ` : "";
  return [date + (far ? kickoffShort(game.kickoff) : said), channel]
    .filter((part) => part !== null)
    .join(" · ");
}

export function undecided(count: number): string {
  return count === 1 ? "One game's clubs aren't known yet." : `${count} games to be decided.`;
}
