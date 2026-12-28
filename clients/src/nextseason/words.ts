/** The sentences and short labels of the early picks page, worked out from the numbers. */
import type { EarlyPlayer } from "../core/api.gen";

/** A free agent in March has no club. */
const clubName = (team: string | null): string => team ?? "no club";

export const ROUND = 12;

export const roundOf = (place: number): number => Math.floor((place - 1) / ROUND) + 1;

/** "RB · DET · 24", with "no club" for a free agent and no age when unknown. */
export function who(player: EarlyPlayer): string {
  return [player.position ?? "", clubName(player.team), player.age === null ? "" : `${player.age}`]
    .filter((part) => part !== "")
    .join(" · ");
}

export const pick = (value: number): string => value.toFixed(1);

/** "3rd in 2026 drafts", or that he wasn't on the list. */
export function lastPick(player: EarlyPlayer, season: string): string {
  return player.lastAveragePick === null
    ? `new since ${season}`
    : `${season} average pick ${pick(player.lastAveragePick)}`;
}

/** "RB3 in 2026"; a man who did not play has no finish. */
export function finish(player: EarlyPlayer, season: string): string {
  return player.finish === null
    ? `no games in ${season}`
    : `${player.position ?? ""}${player.finish} in ${season}`;
}

export interface Change {
  readonly mark: string;
  readonly said: string;
  readonly way: "up" | "down" | "same";
}

/** A move in places: an arrow and a number, and the words for a screen reader. */
export function change(places: number): Change {
  if (places === 0) return { mark: "–", said: "no change", way: "same" };
  const up = places > 0;
  const size = Math.abs(places);
  return {
    mark: `${up ? "▲" : "▼"}${size}`,
    said: `${up ? "up" : "down"} ${size} ${size === 1 ? "place" : "places"}`,
    way: up ? "up" : "down",
  };
}

/** "28 Dec", from "2026-12-28". */
export function day(iso: string): string {
  const [year, month, date] = iso.split("-").map(Number);
  const months = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];
  return year === undefined || month === undefined || date === undefined
    ? iso
    : `${date} ${months[month - 1] ?? ""}`;
}
