/**
 * One fantasy team as a row: its place, its disc, its name with small print under it, and
 * the one number that matters on the right. Every League page behind More lists teams with
 * it, so a team looks the same everywhere. It draws the inside of an `li` or a button.
 */
import type { ComponentChildren, JSX } from "preact";

import { TeamDisc } from "../site/TeamDisc";
import { TeamTap } from "./TeamTap";

/** Green for a gain, red for a loss; the sign is always in the text too. */
export type Tone = "up" | "down" | "flat" | "none";

export function toneOf(value: number): Tone {
  return value > 0 ? "up" : value < 0 ? "down" : "flat";
}

/** A big number with a small word under it. */
export function Figure(props: {
  readonly children: ComponentChildren;
  readonly under?: ComponentChildren;
  readonly tone?: Tone | undefined;
}): JSX.Element {
  return (
    <span class="otl-fig" data-tone={props.tone}>
      <span class="otl-fig-num">{props.children}</span>{" "}
      {props.under !== undefined && <span class="otl-fig-under">{props.under}</span>}
    </span>
  );
}

export function TeamRow(props: {
  readonly team: number;
  readonly name: string;
  readonly mine?: boolean | undefined;
  /** What stands before the disc: a place, or a place with its move under it. */
  readonly place?: ComponentChildren;
  /** The lines under the name. */
  readonly children?: ComponentChildren;
  /** What stands on the right. */
  readonly right?: ComponentChildren;
  readonly size?: "s" | "m" | "l";
  /** The disc opens the team's view; the row (an `ot-taps`) is its touch area. */
  readonly opens?: boolean;
}): JSX.Element {
  const Disc = props.opens === true ? TeamTap : TeamDisc;
  return (
    <>
      {props.place !== undefined && <span class="otl-place">{props.place}</span>}{" "}
      <Disc team={props.team} name={props.name} mine={props.mine} size={props.size ?? "m"} />
      <span class="otl-team-words">
        <strong class="otl-team-name">{props.name}</strong> {props.children}
      </span>{" "}
      {props.right !== undefined && <span class="otl-team-right">{props.right}</span>}
    </>
  );
}
