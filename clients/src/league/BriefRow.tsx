/**
 * A move on This week in as few lines as it can be said: who, by when or for what, what it
 * is worth, and who makes way. The whole row opens its tab, where the same move stands in
 * full (`MoveRow`).
 */
import type { JSX } from "preact";
import { Tap } from "../player/Tap";

import { StatusTag } from "../ui/StatusTag";
import { beforeText, type Move } from "./move-row";
import { toneClass } from "./PlayerRow";

/** What to know of the one the row is about: his position and tag, what is wrong, the bid,
 * by when. */
function Facts(props: { readonly move: Move }): JSX.Element | null {
  const { first, tags, before } = props.move;
  const { position = null, injury = null } = first.player ?? {};
  const words = [
    first.why,
    ...tags.map((tag) => tag.short),
    before === null ? "" : beforeText(before),
  ].filter(Boolean);
  if (!position && !injury && words.length === 0) return null;
  return (
    <span class="otl-brief-facts">
      {position && (
        <span class="op-pos" data-pos={position}>
          {position}
        </span>
      )}{" "}
      {injury && <StatusTag status={injury} beside={first.text} />}{" "}
      {/* A line breaks between two facts, not inside one ("Runs Wed 2:00" over "AM"). */}
      {words.map((word, i) => (
        <span key={word}>
          {i > 0 && " · "}
          <span class="otl-brief-fact">{word}</span>
        </span>
      ))}
    </span>
  );
}

function Worth(props: { readonly move: Move }): JSX.Element | null {
  const { points, span } = props.move;
  if (points === null && span === null) return null;
  return (
    <span class="otl-job-right">
      {points !== null && <span class={`otl-job-pts${toneClass(points)}`}>{points}</span>}{" "}
      {span !== null && <span class="otl-job-span">{span}</span>}
    </span>
  );
}

export function BriefRow(props: { readonly move: Move }): JSX.Element {
  const { first, second, notes } = props.move;
  return (
    <span class="otl-brief ot-taps">
      {first.player === null ? (
        <span class="op-lead">
          <span class="otl-nobody" aria-hidden="true" />
        </span>
      ) : (
        <Tap player={first.player} alone />
      )}
      <span class="otl-brief-top">
        <span class="otl-brief-words">
          <span class="otl-job-title">{first.text}</span> <Facts move={props.move} />
        </span>{" "}
        <Worth move={props.move} />
      </span>{" "}
      {second !== null && (
        <span class="otl-job-detail">
          {second.text}
          {second.why && ` (${second.why})`}{" "}
          {second.player?.injury && (
            <StatusTag status={second.player.injury} beside={second.text} />
          )}
        </span>
      )}{" "}
      {notes.map((note) => (
        <span key={note} class="otl-job-by">
          {note}
        </span>
      ))}
    </span>
  );
}
