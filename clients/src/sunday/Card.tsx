/** One game on the TV: both teams, their points, who has players left and who is likelier. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TeamScoreOut } from "../core/api.gen";
import { percent } from "../core/format";
import { leftText, score } from "../league/around-words";
import { driveOf } from "../league/goal-line";
import { shortName } from "../core/short-name";
import { cardNeed } from "../league/need";
import { TeamDisc } from "../site/TeamDisc";
import type { Card } from "./scores";

export const COUNT_MS = 900;

const still = (): boolean =>
  globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

/** `value`, counted up or down to when it changes; at once where less motion is wanted. */
export function useCounting(value: number | null): number | null {
  const [shown, setShown] = useState(value);
  const last = useRef(value);
  useEffect(() => {
    const from = last.current;
    last.current = value;
    if (from === null || value === null || from === value || still()) {
      setShown(value);
      return undefined;
    }
    let frame = 0;
    const began = performance.now();
    const step = (at: number): void => {
      const done = Math.min(1, Math.max(0, (at - began) / COUNT_MS));
      setShown(done === 1 ? value : from + (value - from) * done);
      if (done < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return shown;
}

/** Under the team's name: who it has near the goal line, else how many it has left. One line
 * either way, so nothing moves. */
function Under({ side }: { readonly side: TeamScoreOut }): JSX.Element {
  const near = side.near;
  if (near === undefined || driveOf(near.drive) !== "near")
    return <span class="osu-left">{leftText(side) ?? ""}</span>;
  return (
    <span class="osu-left osu-goal">
      {shortName(near.name, near.position)}, <span aria-hidden="true">goal line</span>
      {/* A small card has no room for the whole words. */}
      <span class="ot-sr">near the goal line</span>
    </span>
  );
}

function Side(props: { readonly side: TeamScoreOut; readonly you: boolean }): JSX.Element {
  const { side, you } = props;
  const points = useCounting(side.points);
  return (
    <div class="osu-side">
      <TeamDisc team={Number(side.teamId)} name={side.name} mine={false} />
      <p class="osu-team">
        <span class="osu-name">{side.name}</span> {you && <span class="osu-you">You</span>}{" "}
        <Under side={side} />
      </p>{" "}
      <p class="osu-points">{score(points)}</p>
    </div>
  );
}

/** The bar for who is likelier to win, each side's chance at its end. */
function Chances({ card }: { readonly card: Card }): JSX.Element | null {
  const [a, b] = card;
  if (b === undefined || a.chance === null || a.chance <= 0 || a.chance >= 1) return null;
  return (
    <div class="osu-chance">
      <span>{percent(a.chance)}</span>
      <span class="osu-bar" role="img" aria-label={`Chance that ${a.name} wins`}>
        <i style={{ width: `${a.chance * 100}%` }} />
      </span>
      <span>{percent(1 - a.chance)}</span>
    </div>
  );
}

export function GameCard(props: {
  readonly card: Card;
  readonly lead?: boolean;
  /** Your team, marked "You": only a phone's list is given it, never a TV. */
  readonly mine?: string | undefined;
}): JSX.Element {
  const { card, mine } = props;
  const need = cardNeed(card);
  return (
    <li class={props.lead === true ? "osu-card osu-lead" : "osu-card"}>
      {card.map((side) => (
        <Side key={side.teamId} side={side} you={side.teamId === mine} />
      ))}
      <Chances card={card} />
      {need !== "" && <p class="osu-need">{need}</p>}
    </li>
  );
}
