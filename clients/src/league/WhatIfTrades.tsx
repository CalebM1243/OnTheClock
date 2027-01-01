/** "Trades that count": each trade with its players' pictures and what it changed, and a
 * switch to take it back. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { CardMoveOut, CardPlayerOut, WhatIfOut } from "../core/api.gen";
import { TapName } from "../player/Tap";
import { Face } from "./faces";
import { nothingBut } from "./insights";
import { teamLabel, type TeamNames } from "./names";
import { tradeImpact, type TradeImpact } from "./whatif-standings";

type Trade = WhatIfOut["trades"][number];
type Side = Trade["sides"][number];

const SHOWN = 2;

const same = (a: readonly string[], b: readonly string[]): boolean =>
  [...a].sort().join("\u0000") === [...b].sort().join("\u0000");

/** The card's own record of this trade, which has the players behind the names. */
function moveOf(trade: Trade, moves: readonly CardMoveOut[]): CardMoveOut | undefined {
  return moves.find(
    (move) =>
      move.kind === "trade" &&
      move.week === trade.week &&
      move.sides.length === trade.sides.length &&
      trade.sides.every((side) =>
        move.sides.some((other) => other.team === side.team && same(other.gets, side.gets)),
      ),
  );
}

function Player(props: { readonly name: string; readonly player: CardPlayerOut }): JSX.Element {
  const { name, player } = props;
  return (
    <li class="ot-taps">
      <Face name={name} player={player} />
      <span>
        <TapName player={{ ...player, name }}>{name}</TapName>
      </span>
    </li>
  );
}

function SideView(props: {
  readonly side: Side;
  readonly names: TeamNames;
  readonly move: CardMoveOut | undefined;
  readonly instead: string;
}): JSX.Element {
  const { side, names, move, instead } = props;
  const found = move?.sides.find((other) => other.team === side.team);
  return (
    <div class="otl-side">
      {side.gets.length === 0 ? (
        <p class="otl-gave">{instead.charAt(0).toUpperCase() + instead.slice(1)}</p>
      ) : (
        <ul class="otl-players">
          {side.gets.map((name) => {
            const player = found?.getsPlayers[found.gets.indexOf(name)];
            return player === undefined ? (
              <li key={name}>{name}</li>
            ) : (
              <Player key={name} name={name} player={player} />
            );
          })}
        </ul>
      )}
      <p class="otl-side-foot">
        <span class="otl-team-sub">to {teamLabel(names, side.team)}</span>
      </p>
    </div>
  );
}

const signed = (wins: number): string => (wins > 0 ? `+${wins}` : String(wins));

/** One line for each team a trade touched, the person's own first. */
export function changeLines(
  names: TeamNames,
  impact: TradeImpact,
  mine: number | null | undefined,
): string[] {
  const wins = new Map(impact.changed.map((c) => [c.team, c.wins]));
  const spots = new Map(impact.playoffs.map((p) => [p.team, p.madeIt]));
  const teams = [...new Set([...wins.keys(), ...spots.keys()])].sort(
    (a, b) => Number(b === mine) - Number(a === mine),
  );
  return teams.map((team) => {
    const parts: string[] = [];
    const won = wins.get(team);
    if (won !== undefined) parts.push(`${signed(won)} ${Math.abs(won) === 1 ? "win" : "wins"}`);
    const made = spots.get(team);
    if (made !== undefined) parts.push(`${made ? "makes" : "misses"} the playoffs because of it`);
    return `${teamLabel(names, team)}: ${parts.join(", ")}`;
  });
}

function Changes(props: { readonly lines: readonly string[] }): JSX.Element {
  const [all, setAll] = useState(false);
  const { lines } = props;
  if (lines.length === 0) return <p class="otl-team-sub otw-changed">Changed no results.</p>;
  return (
    <>
      <ul class="otw-changed">
        {(all ? lines : lines.slice(0, SHOWN)).map((line) => (
          <li key={line} class="otl-team-sub">
            {line}
          </li>
        ))}
      </ul>
      {lines.length > SHOWN && (
        <button type="button" class="otl-refresh" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show less" : `Show all ${lines.length}`}
        </button>
      )}
    </>
  );
}

export function TradeList(props: {
  readonly whatif: WhatIfOut;
  readonly names: TeamNames;
  readonly moves: readonly CardMoveOut[];
  readonly mine: number | null | undefined;
  readonly undone: ReadonlySet<number>;
  readonly onToggle: (index: number) => void;
}): JSX.Element {
  const { whatif, names, moves, mine, undone } = props;
  const impacts = useMemo(
    () => whatif.trades.map((_, index) => tradeImpact(whatif, index)),
    [whatif],
  );
  return (
    <ul class="otl-teams otl-whatif-trades">
      {whatif.trades.map((trade, index) => {
        const move = moveOf(trade, moves);
        const impact = impacts[index] ?? { changed: [], playoffs: [] };
        const teams = trade.sides.map((side) => teamLabel(names, side.team)).join(" and ");
        return (
          <li key={index} class="otw-item">
            <label class="otw-trade">
              <input
                type="checkbox"
                checked={!undone.has(index)}
                onChange={() => props.onToggle(index)}
              />
              <strong class="otl-team-name">
                Week {trade.week}: {teams}
              </strong>
            </label>
            <div class="otl-sides">
              {trade.sides.map((side) => (
                <SideView
                  key={side.team}
                  side={side}
                  names={names}
                  move={move}
                  instead={nothingBut(trade)}
                />
              ))}
            </div>
            <Changes lines={changeLines(names, impact, mine)} />
          </li>
        );
      })}
    </ul>
  );
}
