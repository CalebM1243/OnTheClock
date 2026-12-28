/** One move in "Lately" as faces (#2744): a pickup is who came and who went; a trade is
 * one card with what each team got, facing the other. It never says who won. */
import type { JSX } from "preact";

import type { ActivityOut, ActivitySideOut, CardPlayerOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { Tap } from "../player/Tap";
import { teamLabel, YOU, type TeamNames } from "./names";
import { TeamTap } from "./TeamTap";

type Way = "added" | "dropped" | "got";

const WORDS: Readonly<Record<Way, string>> = { added: "Added", dropped: "Dropped", got: "Got" };
const MARKS: Readonly<Record<Way, string>> = { added: "+", dropped: "−", got: "" };

function Face(props: { readonly player: CardPlayerOut; readonly way: Way }): JSX.Element {
  const { player, way } = props;
  const about = [player.position, player.team].filter(Boolean).join(" · ");
  return (
    <li class="otl-mv-player ot-taps" data-way={way}>
      <Tap player={player} size={way === "dropped" ? "s" : "m"} />
      <span class="otl-mv-words">
        {way !== "got" && <span class="otl-sr">{WORDS[way]} </span>}
        <strong>{player.name}</strong>
        {about !== "" && <small> {about}</small>}
      </span>
      {MARKS[way] !== "" && (
        <span class="otl-mv-mark" aria-hidden="true">
          {MARKS[way]}
        </span>
      )}
    </li>
  );
}

function New(): JSX.Element {
  return (
    <>
      <span class="otl-new" aria-hidden="true" />
      <span class="otl-sr"> new</span>
    </>
  );
}

function Team(props: {
  readonly team: number;
  readonly names: TeamNames;
  readonly fresh: boolean;
}): JSX.Element {
  const name = teamLabel(props.names, props.team);
  return (
    <div class="otl-lately-team ot-taps">
      <TeamTap team={props.team} name={name} size="s" />
      <strong class="otl-team-name">
        {name}
        {props.fresh && <New />}
      </strong>
    </div>
  );
}

const picksAndMoney = (side: ActivitySideOut, names: TeamNames): string[] => [
  ...side.picks.map((pick) => {
    const whose = pick.fromTeam === side.team ? "" : ` (${teamLabel(names, pick.fromTeam)}'s)`;
    return `${pick.season} ${ordinal(pick.round)}-round pick${whose}`;
  }),
  ...(side.money > 0 ? [`$${side.money}`] : []),
];

interface MoveProps {
  readonly move: ActivityOut;
  readonly names: TeamNames;
  readonly fresh: boolean;
}

function Side(props: {
  readonly side: ActivitySideOut;
  readonly names: TeamNames;
  readonly fresh: boolean;
}): JSX.Element {
  const { side, names } = props;
  const extras = picksAndMoney(side, names);
  return (
    <div class="otl-trade-side">
      <Team team={side.team} names={names} fresh={props.fresh} />
      <p class="otl-trade-got">{side.gets.length + extras.length === 0 ? "Got nothing" : "Got"}</p>
      <ul class="otl-mv-players">
        {side.gets.map((p) => (
          <Face key={p.playerId} player={p} way="got" />
        ))}
      </ul>
      {extras.length > 0 && (
        <ul class="otl-extras">
          {extras.map((words) => (
            <li key={words}>{words}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Trade({ move, names, fresh }: MoveProps): JSX.Element {
  return (
    <div class="otl-trade" data-teams={move.sides.length}>
      <p class="otl-trade-title">Trade</p>
      <div class="otl-trade-sides">
        {move.sides.map((side, i) => (
          <Side key={side.team} side={side} names={names} fresh={fresh && i === 0} />
        ))}
        {move.sides.length === 2 && (
          <span class="otl-trade-arrow" aria-hidden="true">
            ⇄
          </span>
        )}
      </div>
    </div>
  );
}

function Pickup({ move, names, fresh }: MoveProps): JSX.Element {
  return (
    <div class="otl-pickup">
      {move.sides.map((side, i) => (
        <div key={side.team}>
          <Team team={side.team} names={names} fresh={fresh && i === 0} />
          <ul class="otl-mv-players">
            {side.gets.map((p) => (
              <Face key={p.playerId} player={p} way="added" />
            ))}
            {side.gives.map((p) => (
              <Face key={p.playerId} player={p} way="dropped" />
            ))}
          </ul>
        </div>
      ))}
      {(move.paid !== null || move.kind === "commissioner") && (
        <ul class="otl-extras">
          {move.paid !== null && <li>paid ${move.paid}</li>}
          {move.kind === "commissioner" && <li>by the commissioner</li>}
        </ul>
      )}
    </div>
  );
}

/** Whether one of the move's teams is the person's own: its name says so. */
export const isMine = (move: ActivityOut, names: TeamNames): boolean =>
  move.sides.some((side) => teamLabel(names, side.team).endsWith(YOU));

export function LatelyMove(props: MoveProps): JSX.Element {
  const trade = props.move.kind === "trade";
  return (
    <li
      class="otl-move"
      data-kind={trade ? "trade" : "pickup"}
      data-mine={isMine(props.move, props.names) ? "" : undefined}
    >
      {trade ? <Trade {...props} /> : <Pickup {...props} />}
    </li>
  );
}
