/** "Around the league" on a phone (issue #1962): the other games as small score cards in a
 * row that scrolls sideways, so they are seen without a tap. A tap on a game opens both its
 * lineups (issue #2005); "All scores", or a tap on a lone team, swaps the row for the full
 * list. Your own game is left out: the matchup card over
 * this one is that game. */
import type { ComponentChildren, JSX } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";

import type { AroundOut, LeagueGameOut, TeamScoreOut } from "../core/api.gen";
import { percent } from "../core/format";
import { TeamDisc } from "../site/TeamDisc";
import { BothContext } from "./both";
import { callOf, chanceOf, score, winnerOf } from "./around-words";

/** One card of the row: a game, or one team where nobody knows who plays whom. */
export interface Tile {
  /** The full list's row for it (`data-game`). */
  readonly id: string;
  readonly teams: readonly TeamScoreOut[];
  readonly game?: LeagueGameOut;
  /** Its place among the teams by score, when the row is all teams. */
  readonly place?: number;
}

/** What the row holds: every game but yours, then the teams without a known opponent. */
export function tilesOf({ games, ranked }: AroundOut, mine: number | null): readonly Tile[] {
  const others = games.filter((game) =>
    [game.first, game.second].every((side) => Number(side.teamId) !== mine),
  );
  return [
    ...others.map((game) => ({ id: game.first.teamId, teams: [game.first, game.second], game })),
    ...ranked.map((team, i) => ({
      id: team.teamId,
      teams: [team],
      ...(games.length === 0 && { place: i + 1 }),
    })),
  ];
}

/** The line under a game: who is left to play, "Final", or before the first kickoff who is
 * likelier to win. Null where none of that is known. */
export function underOf(game: LeagueGameOut, before: boolean): string | null {
  const { first: a, second: b } = game;
  if (before) {
    const call = callOf(game);
    if (call === null) return null;
    const chance = a.chance ?? 0;
    return call.lead === null
      ? "Even odds"
      : `${percent(Math.max(chance, 1 - chance))} for ${call.lead}`;
  }
  if (a.left === null || b.left === null) return null;
  return a.left === 0 && b.left === 0 ? "Final" : `${a.left} and ${b.left} left`;
}

/** Whether another side of the card has more points. */
const behind = (side: TeamScoreOut, teams: readonly TeamScoreOut[]): boolean =>
  side.points !== null &&
  teams.some((other) => other.points !== null && other.points > (side.points ?? 0));

function Card(props: {
  /** A tap opens both lineups of the game, not its row of the list. */
  readonly lineups?: boolean;
  readonly tile: Tile;
  readonly mine: number | null;
  readonly before: boolean;
  readonly onOpen: (id: string) => void;
}): JSX.Element {
  const { teams, game, place, id } = props.tile;
  const winner = game === undefined ? null : winnerOf(game);
  const under = game === undefined ? null : underOf(game, props.before);
  return (
    <li>
      <button
        type="button"
        class="otl-tile"
        data-both-lineups={props.lineups === true ? id : undefined}
        onClick={() => props.onOpen(id)}
        onFocus={(event) =>
          event.currentTarget.scrollIntoView?.({ block: "nearest", inline: "nearest" })
        }
      >
        {teams.map((side) => (
          <span
            key={side.teamId}
            class="otl-tile-side"
            data-behind={game !== undefined && behind(side, teams)}
            data-won={winner === Number(side.teamId)}
            data-odds={game !== undefined && !props.before && chanceOf(game, side) !== null}
            style={game === undefined ? undefined : { "--p": chanceOf(game, side) ?? 0 }}
          >
            {place !== undefined && <span class="otl-tile-place">{place}</span>}{" "}
            <TeamDisc
              team={Number(side.teamId)}
              name={side.name}
              mine={Number(side.teamId) === props.mine}
              size="s"
            />
            <span class="otl-tile-name">{side.name}</span>{" "}
            {!props.before && <span class="otl-tile-pts">{score(side.points)}</span>}
          </span>
        ))}{" "}
        {under !== null && <span class="otl-tile-under">{under}</span>}
      </button>
    </li>
  );
}

export function ScoreStrip(props: {
  readonly tiles: readonly Tile[];
  readonly mine: number | null;
  readonly before: boolean;
  /** How the scores are to be read, under the title. */
  readonly notes: ComponentChildren;
  /** The full list, in place of the row once asked for. */
  readonly children: ComponentChildren;
}): JSX.Element {
  // false: the row. true: the full list. A team's id: the full list, opened at its row.
  const [open, setOpen] = useState<boolean | string>(false);
  const card = useRef<HTMLElement>(null);
  useEffect(() => {
    if (typeof open !== "string") return;
    const rows = [...(card.current?.querySelectorAll<HTMLElement>("[data-game]") ?? [])];
    rows.find((row) => row.dataset.game === open)?.focus();
  }, [open]);
  const shown = open !== false;
  const both = useContext(BothContext);
  const onTile = (tile: Tile): void => {
    if (both !== null && tile.game !== undefined) both.open(tile.id);
    else setOpen(tile.id);
  };
  return (
    <section ref={card} class="ots-card otl-otherscores" aria-labelledby="otl-around-title">
      <div class="otl-scoresbar">
        <h2 id="otl-around-title">Around the league</h2>
        <button
          type="button"
          class="otl-allscores"
          aria-expanded={shown}
          onClick={() => setOpen(!shown)}
        >
          {shown ? "Fewer scores" : "All scores"}
        </button>
      </div>
      {props.notes}
      {shown ? (
        props.children
      ) : (
        <ul class="otl-strip">
          {props.tiles.map((tile) => (
            <Card
              key={tile.id}
              tile={tile}
              mine={props.mine}
              before={props.before}
              lineups={both !== null && tile.game !== undefined}
              onOpen={() => onTile(tile)}
            />
          ))}
        </ul>
      )}
    </section>
  );
}
