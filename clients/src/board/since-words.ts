/** The sentences of "Since you last looked": plain words for each change. */
import { ordinal } from "../core/ordinal";
import { clubOf } from "../teams/clubs";
import type { ChangedPlayerOut } from "./since-load";

export const sinceDay = (day: string): string =>
  new Date(`${day}T12:00:00Z`).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  });

const city = (code: string): string => clubOf(code)?.city ?? code;

const GROUPS: Readonly<Record<string, string>> = {
  QB: "quarterbacks",
  RB: "running backs",
  WR: "wide receivers",
  TE: "tight ends",
};

function clubWords(move: NonNullable<ChangedPlayerOut["movedClub"]>): string {
  return move.after === null || move.after === undefined
    ? "No club now."
    : `Now with ${city(move.after)}.`;
}

function injuryWords(move: NonNullable<ChangedPlayerOut["injury"]>): string {
  const { before, after } = move;
  if (!after) return "No longer listed as hurt.";
  return before ? `${before} to ${after}.` : `Now listed as ${after}.`;
}

function placeWords(move: NonNullable<ChangedPlayerOut["place"]>): string {
  const { before, after, position, club } = move;
  const among = `${city(club)}'s ${GROUPS[position] ?? position}`;
  if (!after) return `Off the chart of ${among}.`;
  return before
    ? `${ordinal(before)} to ${ordinal(after)} among ${among}.`
    : `Now ${ordinal(after)} among ${among}.`;
}

/** Every change of one player, in one line. */
export function changeWords(player: ChangedPlayerOut): string {
  return [
    player.movedClub ? clubWords(player.movedClub) : "",
    player.injury ? injuryWords(player.injury) : "",
    player.place ? placeWords(player.place) : "",
  ]
    .filter((part) => part !== "")
    .join(" ");
}

export function countWords(count: number, since: string): string {
  const day = sinceDay(since);
  if (count === 0) return `Nothing changed on your list since ${day}.`;
  return count === 1
    ? `1 change on your list since ${day}.`
    : `${count} changes on your list since ${day}.`;
}
