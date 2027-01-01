/** The bracket itself: one list of games for each side's round, the Super Bowl in the
 * middle. A narrow screen shows one round at a time. */
import { useState } from "preact/hooks";
import type { JSX } from "preact";

import type {
  NflPlayoffsOut,
  PlayoffGameOut,
  PlayoffMineOut,
  PlayoffMyPlayersOut,
} from "../core/api.gen";
import { logoUrl, PlayerPic } from "../ui/PlayerPic";
import { columns, gameLine, keyOf, stillIn, type Column } from "./words";

type Mine = ReadonlyMap<string, PlayoffMineOut>;

function Side(props: {
  readonly team: string;
  readonly score: number | null;
  readonly won: boolean;
  readonly lost: boolean;
}): JSX.Element {
  const [failed, setFailed] = useState(false);
  const logo = logoUrl(props.team);
  return (
    <span class="nb-side" data-won={props.won || undefined} data-lost={props.lost || undefined}>
      {logo === "" || failed ? (
        <span class="nb-nologo" aria-hidden="true" />
      ) : (
        <img
          class="nb-logo"
          alt=""
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          width="20"
          height="20"
          onError={() => setFailed(true)}
          src={logo}
        />
      )}
      <strong>{props.team}</strong>
      {props.won && <span class="nb-sr"> won</span>}
      <span class="nb-score">{props.score ?? ""}</span>
    </span>
  );
}

/** The game's best players, and the person's own who aren't among them. */
function Players(props: { readonly game: PlayoffGameOut; readonly mine: Mine }): JSX.Element {
  const { game, mine } = props;
  const listed = new Set(game.players.map(keyOf));
  const others = [...mine]
    .filter(([key, p]) => !listed.has(key) && (p.team === game.away || p.team === game.home))
    .map(([, p]) => p);
  return (
    <div class="nb-players">
      {game.players.length > 0 && (
        <ul aria-label="Best players, PPR points">
          {game.players.map((p) => (
            <li key={p.playerId}>
              <PlayerPic player={p} source="sleeper" size="s" />
              <span class="nb-who">
                {p.name}
                <span class="nb-under">
                  {p.team} {p.position}
                  {mine.has(keyOf(p)) && <b class="nb-yours"> Yours</b>}
                </span>
              </span>
              <span class="nb-points">{p.points.toFixed(1)}</span>
            </li>
          ))}
        </ul>
      )}
      {others.length > 0 && (
        <p class="nb-others">
          {game.players.length > 0 ? "Also yours: " : "Yours: "}
          {others.map((p) => `${p.name} (${p.team})`).join(", ")}
        </p>
      )}
    </div>
  );
}

function Game(props: { readonly game: PlayoffGameOut; readonly mine: Mine }): JSX.Element {
  const { game, mine } = props;
  const [open, setOpen] = useState(false);
  const yours = [...mine.values()].filter((p) => p.team === game.away || p.team === game.home);
  const opens = game.players.length > 0 || yours.length > 0;
  const face = (
    <>
      {[
        [game.away, game.awayScore],
        [game.home, game.homeScore],
      ].map(([team, score]) => (
        <Side
          key={team}
          team={team as string}
          score={score as number | null}
          won={game.winner === team}
          lost={game.winner !== null && game.winner !== team}
        />
      ))}
      <span class="nb-under">
        {gameLine(game)}
        {yours.length > 0 && <b class="nb-yours"> · {yours.length} yours</b>}
      </span>
    </>
  );
  return (
    <li class="nb-game">
      {opens ? (
        <button type="button" class="nb-face" aria-expanded={open} onClick={() => setOpen(!open)}>
          {face}
        </button>
      ) : (
        <div class="nb-face">{face}</div>
      )}
      {open && opens && <Players game={game} mine={mine} />}
    </li>
  );
}

function ColumnList(props: {
  readonly column: Column;
  readonly shown: boolean;
  readonly mine: Mine;
  readonly weekOff: readonly string[];
}): JSX.Element {
  const { column, mine } = props;
  return (
    <section class="nb-col" data-round={column.round} data-shown={props.shown || undefined}>
      <h2>{column.heading}</h2>
      <ul>
        {column.games.map((g) => (
          <Game key={`${g.away}-${g.home}`} game={g} mine={mine} />
        ))}
        {Array.from({ length: column.unknown }, (_, n) => (
          <li key={n} class="nb-game nb-unknown">
            To be decided
          </li>
        ))}
      </ul>
      {props.weekOff.length > 0 && <p class="nb-under">Week off: {props.weekOff.join(", ")}</p>}
    </section>
  );
}

const SHORT = ["Wild card", "Divisional", "Conference", "Super Bowl"] as const;

export function BracketView(props: {
  readonly playoffs: NflPlayoffsOut;
  readonly mine: PlayoffMyPlayersOut | null;
}): JSX.Element {
  const { playoffs } = props;
  const [chosen, setRound] = useState<number | null>(null);
  const round = chosen ?? playoffs.current;
  const players = props.mine?.players ?? [];
  const mine: Mine = new Map(players.map((p) => [keyOf(p), p]));
  const all = columns(playoffs.rounds);
  return (
    <>
      {playoffs.champion !== null && (
        <p class="nb-champion">
          <strong>{playoffs.champion}</strong> won the {playoffs.season} Super Bowl.
        </p>
      )}
      {players.length > 0 && playoffs.champion === null && <p>{stillIn(playoffs, players)}</p>}
      {props.mine?.failed === true && (
        <p class="nb-under">Some of your leagues couldn't be read, so players may be missing.</p>
      )}
      <div class="ot-seg nb-seg" role="group" aria-label="Round">
        {SHORT.slice(0, playoffs.rounds.length).map((name, n) => (
          <button key={name} type="button" aria-pressed={n === round} onClick={() => setRound(n)}>
            {name}
          </button>
        ))}
      </div>
      <div class="nb-bracket">
        {all.map((column) => (
          <ColumnList
            key={column.key}
            column={column}
            shown={column.round === round}
            mine={mine}
            weekOff={
              column.round === 0
                ? playoffs.weekOff.filter((_, n) =>
                    column.key.startsWith("AFC")
                      ? n < playoffs.weekOff.length / 2
                      : n >= playoffs.weekOff.length / 2,
                  )
                : []
            }
          />
        ))}
      </div>
    </>
  );
}
