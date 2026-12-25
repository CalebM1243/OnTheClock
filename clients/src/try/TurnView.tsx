/** One turn: ours first with its reasons, the other three, and the team so far. */
import type { JSX } from "preact";
import type { Ref } from "preact";

import { percent } from "../core/format";
import { PlayerCell } from "../ui/PlayerPic";
import { Pic } from "../ui/pics";
import type { Board, Choice, Seen } from "./data";
import { behindWords, sinceWords, whyOurs } from "./words";

/** A pack's player, as the picture pieces want one. */
export function player(p: {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly nflTeam?: string | null;
}) {
  return { playerId: p.playerId, name: p.name, position: p.position, team: p.nflTeam ?? null };
}

function Odds(props: { readonly stays: number | null }): JSX.Element | null {
  if (props.stays === null) return null;
  return (
    <span class="try-odds">
      {percent(props.stays)}
      <small>lasts to your next</small>
    </span>
  );
}

function Ours(props: {
  readonly choice: Choice;
  readonly reasons: readonly string[];
  readonly onPick: () => void;
}): JSX.Element {
  const { choice } = props;
  return (
    <section class="ots-card try-ours" aria-label="Our pick">
      <p class="ots-kicker">Our pick</p>
      <div class="try-head">
        <PlayerCell player={player(choice)} source="sleeper" />
        <Odds stays={choice.stays} />
      </div>
      <ul>
        {props.reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>
      <button type="button" class="ot-btn try-wide" data-kind="primary" onClick={props.onPick}>
        Draft {choice.name}
      </button>
    </section>
  );
}

export function TeamLine(props: { readonly team: readonly Seen[] }): JSX.Element | null {
  if (props.team.length === 0) return null;
  return (
    <div class="try-team">
      Your team:
      {props.team.map((p) => (
        <span key={p.pickNo}>
          <Pic player={player(p)} size="s" />
          {p.name}
        </span>
      ))}
    </div>
  );
}

export function TurnView(props: {
  readonly board: Board;
  readonly heading: Ref<HTMLHeadingElement>;
  readonly onPick: (choice: number) => void;
}): JSX.Element {
  const { board } = props;
  const [ours, ...others] = board.choices;
  return (
    <>
      <div class="try-clock">
        <p class="ots-kicker">You're on the clock</p>
        <h2 ref={props.heading} tabIndex={-1}>
          Round {board.round}, pick {board.roundPick}. Take your time.
        </h2>
        <p>{sinceWords(board.since, board.team.length === 0)}</p>
      </div>
      {ours !== undefined && (
        <Ours choice={ours} reasons={whyOurs(board)} onPick={() => props.onPick(0)} />
      )}
      <ul class="try-others">
        {others.map((choice, i) => (
          <li key={choice.playerId}>
            <button
              type="button"
              class="ot-btn try-other"
              data-wrap="true"
              onClick={() => props.onPick(i + 1)}
            >
              <PlayerCell
                player={player(choice)}
                source="sleeper"
                more={<span>{behindWords(choice.behindBest)}</span>}
              >
                <span class="ot-sr">. Draft him.</span>
              </PlayerCell>
              <Odds stays={choice.stays} />
            </button>
          </li>
        ))}
      </ul>
      <TeamLine team={board.team} />
    </>
  );
}
