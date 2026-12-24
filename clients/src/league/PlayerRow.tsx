/**
 * One piece of advice as a row with faces: the player to start or add, the one who makes
 * way for him, what it is worth on the right and small print below. This week, Lineup and
 * Waivers all draw their rows with it, so a move looks the same on every tab.
 */
import type { ComponentChildren, JSX } from "preact";

import type { PicPlayer } from "../ui/PlayerPic";
import { Pic } from "./pics";

/** One half of a row: his picture, what to do, then position, team and points. */
export function Half(props: {
  /** Null for a spot with nobody in it: an empty ring, or no picture in the second half. */
  readonly player: PicPlayer | null;
  /** What to do, with his name in it. */
  readonly text: ComponentChildren;
  /** His points, or what else stands beside his team. */
  readonly points?: string | null;
  /** The second half: smaller and greyer, the player who makes way. */
  readonly out?: boolean;
}): JSX.Element {
  const { player } = props;
  const out = props.out === true;
  const points = props.points ?? null;
  return (
    <span class={out ? "otl-half otl-half-out" : "otl-half"}>
      {player !== null && <Pic player={player} />}
      {player === null && !out && (
        <span class="op-lead">
          <span class="otl-nobody" aria-hidden="true" />
        </span>
      )}
      <span class="otl-half-words">
        <span class={out ? "otl-job-detail" : "otl-job-title"}>{props.text}</span>{" "}
        {player !== null && (
          <span class="op-meta">
            {player.position !== null && (
              <span class="op-pos" data-pos={player.position}>
                {player.position}
              </span>
            )}{" "}
            {player.team !== null && <span>{player.team}</span>}{" "}
            {points !== null && <span class="otl-half-pts">{points}</span>}
          </span>
        )}
      </span>
    </span>
  );
}

/** A tag's words, and the whole sentence behind them where they are cut short. */
export interface RowTag {
  readonly short: string;
  readonly full?: string;
}

/** A short word on a row. A screen reader hears the whole sentence, not the short form. */
export function Tag({ short, full }: RowTag): JSX.Element {
  if (full === undefined || full === short) return <span class="otl-tag">{short}</span>;
  return (
    <span class="otl-tag" title={full}>
      <span aria-hidden="true">{short}</span>
      <span class="ot-sr">{full}</span>
    </span>
  );
}

/** The two halves with what goes under them, and the number on the right. */
export function PlayerRow(props: {
  readonly first: JSX.Element;
  readonly second?: JSX.Element | null;
  /** Small lines under the halves; empty ones are left out. */
  readonly by?: readonly ComponentChildren[];
  /** What it is worth ("+2.1 pts"): green with a plus. */
  readonly points?: string | null;
  readonly span?: string | null;
  /** A few words each about this row ("Bid $7"), side by side. */
  readonly tags?: readonly RowTag[];
}): JSX.Element {
  const second = props.second ?? null;
  const points = props.points ?? null;
  const tags = props.tags ?? [];
  const by = (props.by ?? []).filter((line) => line !== null && line !== "" && line !== false);
  return (
    <>
      <span class="otl-job-main" data-two={second !== null}>
        {props.first} {second}
      </span>{" "}
      {points !== null && (
        <span class="otl-job-right">
          <span class={`otl-job-pts${points.startsWith("+") ? " ot-up" : ""}`}>{points}</span>{" "}
          {(props.span ?? null) !== null && <span class="otl-job-span">{props.span}</span>}
        </span>
      )}{" "}
      {tags.length > 0 && (
        <span class="otl-job-tags">
          {tags.map((tag) => (
            <Tag key={tag.short} {...tag} />
          ))}
        </span>
      )}{" "}
      {by.length > 0 && (
        <span class="otl-job-bys">
          {by.map((line, i) => (
            <span key={i} class="otl-job-by">
              {line}
            </span>
          ))}
        </span>
      )}
    </>
  );
}
