/**
 * One piece of advice as a row with faces: the player to start or add, the one who makes
 * way for him, what it is worth on the right and small print below. This week, Lineup and
 * Waivers all draw their rows with it, so a move looks the same on every tab.
 */
import { Fragment, type ComponentChildren, type JSX } from "preact";
import { Tap } from "../player/Tap";
import { useState } from "preact/hooks";

import type { PicPlayer } from "../ui/PlayerPic";
import { PlayerMeta } from "../ui/PlayerMeta";

/** A player as the rows draw him: his picture, then position, team and status. */
export interface RowPlayer extends PicPlayer {
  readonly injury?: string | null;
}

/** One half of a row: his picture, what to do, then position, team and points. */
export function Half(props: {
  /** Null for a spot with nobody in it: an empty ring, or no picture in the second half. */
  readonly player: RowPlayer | null;
  /** What to do, with his name in it. */
  readonly text: ComponentChildren;
  /** His points, or what else stands beside his team. */
  readonly note?: string | null;
  /** Words about him after his status: "New". */
  readonly marks?: readonly RowTag[];
  /** A last thing on his second line, after the marks. */
  readonly extra?: ComponentChildren;
  /** Whom he plays, where his club would stand. */
  readonly meets?: ComponentChildren;
  /** The second half: smaller and greyer, the player who makes way. */
  readonly out?: boolean;
  /** The rest of the row does something else, so only his picture opens him. */
  readonly alone?: boolean;
}): JSX.Element {
  const { player } = props;
  const out = props.out === true;
  return (
    <span class={`otl-half ot-taps${out ? " otl-half-out" : ""}`}>
      {player !== null && <Tap player={player} alone={props.alone === true} />}
      {player === null && !out && (
        <span class="op-lead">
          <span class="otl-nobody" aria-hidden="true" />
        </span>
      )}
      <span class="otl-half-words">
        <span class={out ? "otl-job-detail" : "otl-job-title"}>{props.text}</span>{" "}
        {player !== null && (
          <PlayerMeta
            meets={props.meets}
            player={player}
            beside={props.text}
            marks={[
              ...(props.marks ?? []).map((mark) => <Tag key={mark.short} {...mark} />),
              props.extra,
            ]}
            notes={[props.note ?? null]}
          />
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

/** A short word on a row. A screen reader hears the whole sentence, not the short form.
 * With `onOpen` a tap shows the sentence too: there is no hover on a phone. */
export function Tag(props: RowTag & { readonly onOpen?: () => void }): JSX.Element {
  const { short, full, onOpen } = props;
  if (full === undefined || full === short) return <span class="otl-tag">{short}</span>;
  const words = (
    <>
      <span aria-hidden="true">{short}</span>
      <span class="ot-sr">{full}</span>
    </>
  );
  const tag = (
    <span class="otl-tag" title={full}>
      {words}
    </span>
  );
  if (onOpen === undefined) return tag;
  return (
    <button type="button" class="otl-tag-tap" onClick={onOpen}>
      {tag}
    </button>
  );
}

/** Green with a plus, red with a minus, else plain. */
export function toneClass(points: string): string {
  return points.startsWith("+") ? " ot-up" : points.startsWith("−") ? " ot-down" : "";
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
  const [open, setOpen] = useState<string | null>(null);
  const second = props.second ?? null;
  const points = props.points ?? null;
  const span = props.span ?? null;
  const tags = props.tags ?? [];
  const said = tags.find((tag) => tag.short === open)?.full;
  const by = [said, ...(props.by ?? [])].filter(Boolean);
  return (
    <>
      <span class="otl-job-main" data-two={second !== null}>
        {props.first} {second}
      </span>{" "}
      {(points !== null || span !== null) && (
        <span class="otl-job-right">
          {points !== null && <span class={`otl-job-pts${toneClass(points)}`}>{points}</span>}{" "}
          {span !== null && <span class="otl-job-span">{span}</span>}
        </span>
      )}{" "}
      {tags.length > 0 && (
        <span class="otl-job-tags">
          {tags.map((tag) => {
            const tap = (): void => setOpen(open === tag.short ? null : tag.short);
            return (
              <Fragment key={tag.short}>
                <Tag {...tag} onOpen={tap} />{" "}
              </Fragment>
            );
          })}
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
