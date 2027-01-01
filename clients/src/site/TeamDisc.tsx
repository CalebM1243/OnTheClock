/**
 * A fantasy team's disc: one or two letters of its name on a color of its own (issue
 * #1237), so a team is found at a glance in every league table. The color comes from the
 * team's number in the league, so it is the same on every page and no two of a league's
 * first 14 teams share one. Your own team wears an amber ring.
 *
 * The picture the team's manager chose covers the letters once it has loaded (issue #1454);
 * one that is slow, blocked or gone leaves the letters. Nothing moves either way.
 *
 * Decoration beside the name: hidden from screen readers, and never the only sign. The
 * letters are drawn by the style sheet from `data-letters`, so they stay out of copied text.
 */
import type { JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import { TeamPictures } from "./team-pictures";

import { YOU } from "../league/names";

/** Fills that carry white letters (4.5:1 or more, see the test), in an order that keeps
 * neighbors apart. No plain red or green: those mean a loss and a gain. */
export const TEAM_FILLS = [
  "#2f66ad",
  "#8f4a1c",
  "#7a45b5",
  "#0f7078",
  "#a83e7c",
  "#5e6a1f",
  "#4d56c4",
  "#856011",
  "#4a6577",
  "#94486a",
  "#1d7391",
  "#74584a",
  "#5b4a86",
  "#3f6b5c",
] as const;

export function teamFill(team: number): string {
  const count = TEAM_FILLS.length;
  return TEAM_FILLS[(((Math.trunc(team) - 1) % count) + count) % count] ?? TEAM_FILLS[0];
}

/** The first character as people see it, so an emoji or an accent is never cut in half. */
function firstCharacter(text: string): string {
  const [first] = new Intl.Segmenter("en", { granularity: "grapheme" }).segment(text);
  return first?.segment ?? "";
}

/** The one place that makes a team's letters. "Sunday Scaries": "SS"; the default "Team 10":
 * "10", or a league of them would read T1, T1, T1; "🏈🔥 Chopped": "C"; only emoji: the first one; empty: "?".
 * The " (you)" after your own team's name doesn't count. */
export function teamLetters(label: string): string {
  const name = label.replace(/ \(you\)$/, "");
  const plain = /^\s*team\s+(\d{1,2})\s*$/i.exec(name);
  if (plain?.[1] !== undefined) return plain[1];
  const words = name
    .replace(/[^\p{L}\p{N}\s]/gu, "")
    .split(/\s+/)
    .filter((word) => word !== "" && !/^(the|a|of|and)$/i.test(word));
  const first = firstCharacter(words[0] ?? "");
  if (first === "") return firstCharacter(name.trim()) || "?";
  const last = words.length > 1 ? firstCharacter(words[words.length - 1] ?? "") : "";
  return (first + last).toUpperCase();
}

/** The picture over the letters, unseen until it has loaded. */
function Picture(props: { readonly src: string }): JSX.Element | null {
  const [state, setState] = useState<"loading" | "shown" | "failed">("loading");
  if (state === "failed") return null;
  return (
    <img
      alt=""
      loading="lazy"
      decoding="async"
      referrerPolicy="no-referrer"
      data-shown={state === "shown" ? "" : undefined}
      onLoad={() => setState("shown")}
      onError={() => setState("failed")}
      src={props.src}
    />
  );
}

export function TeamDisc(props: {
  /** The team's number in its league. */
  readonly team: number;
  readonly name: string;
  readonly mine?: boolean | undefined;
  /** s 28 px (dense tables), m 40 px (lists), l 64 px (the team that leads a page). */
  readonly size?: "s" | "m" | "l";
  /** The number isn't this league's team (a league, or a draft spot): letters only. */
  readonly plain?: boolean;
}): JSX.Element {
  const pictures = useContext(TeamPictures);
  const src = props.plain === true ? undefined : pictures.get(props.team);
  // A name marked as the person's own gets the ring without being told.
  const mine = props.mine ?? props.name.endsWith(YOU);
  return (
    <span
      class={`ots-team ots-team-${props.size ?? "m"}`}
      style={{ "--fill": teamFill(props.team) }}
      data-letters={teamLetters(mine ? props.name.replace(YOU, "") : props.name)}
      data-mine={mine ? "" : undefined}
      aria-hidden="true"
    >
      {src === undefined ? null : <Picture key={src} src={src} />}
    </span>
  );
}

export const TEAM_DISC_CSS = `
.ots-team { --d: 40px; display: inline-flex; align-items: center; justify-content: center; flex: none; box-sizing: border-box; width: var(--d); height: var(--d); border-radius: 50%; background: linear-gradient(160deg, color-mix(in srgb, var(--fill), #fff 8%), var(--fill) 60%); color: #fff; font-family: var(--ot-font-head); font-size: calc(var(--d) * .42); font-weight: 700; line-height: 1; vertical-align: middle; }
.ots-team { position: relative; }
.ots-team::after { content: attr(data-letters); }
.ots-team img { position: absolute; inset: 0; z-index: 1; width: 100%; height: 100%; border-radius: 50%; object-fit: cover; background: var(--fill); opacity: 0; }
.ots-team img[data-shown] { opacity: 1; outline: 1px solid var(--ot-picture-edge); outline-offset: -1px; }
.ots-team-s { --d: 28px; } .ots-team-l { --d: 64px; }
.ots-team[data-mine] { box-shadow: 0 0 0 2px var(--ot-surface), 0 0 0 4px var(--ot-accent-mark); }
@media (forced-colors: active) { .ots-team { border: 1px solid CanvasText; } }
@media print { .ots-team { display: none; } }
`;
