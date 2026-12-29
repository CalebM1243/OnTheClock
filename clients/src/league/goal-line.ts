/** Who has the ball, and who is near the goal line (issue #2874): what a picture's ring and
 * the line under the score say. Nothing here changes a number. */
import { useEffect, useRef, useState } from "preact/hooks";

import type { DriveOut, LineupNameOut, LineupOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { CLOCK_KEPT_MS } from "./clock-line";

/** "near": his club has the ball inside the 20. "ball": it has it elsewhere. */
export type Drive = "near" | "ball";

/** Undefined once the read is too old to say anything of now. */
export function driveOf(drive: DriveOut | undefined): Drive | undefined {
  if (drive === undefined || !(Date.now() - Date.parse(drive.asOf) <= CLOCK_KEPT_MS))
    return undefined;
  return drive.redZone ? "near" : "ball";
}

export const NEAR_WORDS = "near the goal line";

/** About what fits on one line of a phone. */
const FITS = 46;

const near = (players: readonly LineupNameOut[] | null | undefined): string[] =>
  (players ?? [])
    .filter((p) => driveOf(p.drive) === "near")
    .map((p) => shortName(p.name, p.position).replaceAll(" ", "\u00a0"));

function sentence(names: readonly string[], before: string): string {
  const [first = "", ...rest] = names;
  const all =
    rest.length === 0 ? first : `${names.slice(0, -1).join(", ")} and ${names.at(-1) ?? ""}`;
  const said = `${before}${all} ${rest.length === 0 ? "is" : "are"} ${NEAR_WORDS}.`;
  if (said.length <= FITS || rest.length === 0) return said;
  return `${before}${first} and ${rest.length} more are ${NEAR_WORDS}.`;
}

/** "J. Jessup is near the goal line.": yours first, theirs only if none of yours; "" when
 * nobody is. Starters only. */
export function nearLine(lineup: LineupOut): string {
  const { live } = lineup;
  const mine = near(live?.leftNames);
  if (mine.length > 0) return sentence(mine, "");
  const theirs = near(live?.opponentLeftNames);
  return theirs.length > 0 ? sentence(theirs, "Theirs: ") : "";
}

const SAID_AGAIN_MS = 60_000;

/** `words` for a screen reader: a new sentence at most once a minute. */
export function useCalmly(words: string): string {
  const [said, setSaid] = useState("");
  const at = useRef(-Infinity);
  useEffect(() => {
    if (words === "") {
      setSaid("");
      return undefined;
    }
    const say = (): void => {
      at.current = Date.now();
      setSaid(words);
    };
    const wait = at.current + SAID_AGAIN_MS - Date.now();
    if (wait <= 0) {
      say();
      return undefined;
    }
    const timer = setTimeout(say, wait);
    return () => clearTimeout(timer);
  }, [words]);
  return said;
}
