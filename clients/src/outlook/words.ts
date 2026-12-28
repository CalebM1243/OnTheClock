/** What the weather page says about a game, and the orders its games and clubs stand in. */
import type { OutlookGame } from "../core/api.gen";

const ROOFS: Record<OutlookGame["roof"], string> = {
  dome: "Dome",
  closed: "Roof closed",
  open: "Roof open",
  may_close: "Roof may close",
  outdoors: "Open air",
  unknown: "",
};

export const roofWords = (game: OutlookGame): string => ROOFS[game.roof];

/** "Friday evening", in the reader's own time zone. */
export function partOfDay(at: string): string {
  const when = new Date(at);
  if (Number.isNaN(when.getTime())) return "";
  const day = new Intl.DateTimeFormat("en-US", { weekday: "long" }).format(when);
  const hour = when.getHours();
  const part = hour < 5 ? "night" : hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening";
  return `${day} ${part}`;
}

/** The weather in words; "" where there is nothing to say (under a roof, or started). */
export function skyWords(game: OutlookGame): string {
  if (game.sky === "later") {
    const from = game.forecastFrom === null ? "" : partOfDay(game.forecastFrom);
    return from === "" ? "Forecast closer to kickoff" : `Forecast from ${from}`;
  }
  if (game.sky === "nowhere") return "No forecast here";
  if (game.sky === "unread") return "The forecast couldn't be read just now";
  if (game.sky !== "ready") return "";
  const degrees = game.tempF === null ? "" : `${game.tempF}°F`;
  // Snow is wet too, and we have no rule for it: the temperature alone is said.
  const sky = game.rain ? `Rain, ${game.rainMm} mm` : (game.rainMm ?? 0) < 1 ? "No rain" : "";
  return [sky, degrees].filter((part) => part !== "").join(" · ");
}

export const byKickoff = (games: readonly OutlookGame[]): readonly OutlookGame[] =>
  [...games].sort((a, b) => Date.parse(a.kickoff) - Date.parse(b.kickoff));

/** "Sunday 12:00 PM". */
export function kickoffWords(kickoff: string): string {
  const at = Date.parse(kickoff);
  if (Number.isNaN(at)) return "Time not set";
  const day = new Intl.DateTimeFormat("en-US", { weekday: "long" }).format(at);
  const time = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" });
  return `${day} ${time.format(at)}`;
}

export interface Club {
  readonly team: string;
  readonly against: string;
  readonly points: number;
}

/** Every club with a figure, most expected points first. */
export function clubsByPoints(games: readonly OutlookGame[]): readonly Club[] {
  const clubs = games.flatMap((g) =>
    g.homePoints === null || g.awayPoints === null
      ? []
      : [
          { team: g.away, against: `at ${g.home}`, points: g.awayPoints },
          { team: g.home, against: `vs ${g.away}`, points: g.homePoints },
        ],
  );
  return clubs.sort((a, b) => b.points - a.points || a.team.localeCompare(b.team));
}

/** "3 hours ago", "20 minutes ago". */
export function ageWords(at: string, now: number): string {
  const minutes = Math.max(0, Math.round((now - Date.parse(at)) / 60_000));
  if (minutes < 60) return `${minutes} ${minutes === 1 ? "minute" : "minutes"} ago`;
  const hours = Math.round(minutes / 60);
  return `${hours} ${hours === 1 ? "hour" : "hours"} ago`;
}
