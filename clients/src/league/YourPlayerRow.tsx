/** One of "Your players" as a row (issue #3075): his face, his name, his game as the Lineup
 * page writes it, and his points. What he has scored is the big number; what is expected of
 * him is lighter and says "proj". */
import type { JSX } from "preact";

import type { LineupPlayerOut } from "../core/api.gen";
import { Tap, type TapPlayer } from "../player/Tap";
import { PlayerMeta } from "../ui/PlayerMeta";
import { leagueKey, type MyLeague } from "./all-leagues";
import { heldText, spanText, type PlayerRow } from "./all-players";
import { clockLine } from "./clock-line";
import { PicturesFrom } from "./pics";
import { onHisBye, rowWhen, satOut, seatStage } from "./seat-game";

const SITE_PATH = (league: MyLeague): string => {
  const path = `#lineup/${league.platform}/${league.leagueId}`;
  return league.platform === "sleeper" ? `${path}/${league.username ?? ""}` : path;
};

const PARTS = [
  ["starts", "you start him"],
  ["bench", "on your bench"],
  ["against", "plays against you"],
] as const;

/** He, with a league of yours that has him, on the site his id is from. */
export function tapped(row: PlayerRow): TapPlayer {
  const league = [...row.starts, ...row.bench, ...row.against].find(
    (one) => one.platform === row.platform,
  );
  if (league === undefined) return { ...row.player, playerId: "" };
  const { platform, leagueId, username } = league;
  return { ...row.player, at: { platform, leagueId, username: username ?? "" } };
}

interface GameWords {
  readonly words: string;
  /** After it: the clock, or that he plays now. */
  readonly now: string;
  readonly live: boolean;
}

/** "vs DAL · Sun 3:05 PM", "KC 17-10 DAL · Q3 4:12" while the score is fresh, "Bye"; `null`
 * where the answer says nothing of his game. */
function gameOf(seat: LineupPlayerOut | null, current: boolean): GameWords | null {
  if (seat === null) return null;
  if (seat.meets === undefined && onHisBye(seat)) return { words: "Bye", now: "", live: false };
  const stage = seatStage(seat);
  const clock = satOut(seat) ? null : clockLine(seat.team, seat.game, stage, current);
  if (clock !== null) return { words: clock.score, now: clock.time, live: clock.live };
  const { meets } = seat;
  const words = meets === undefined ? "" : `${meets.home ? "vs" : "at"} ${meets.opponent}`;
  const now = rowWhen(seat, current);
  return words === "" && now === "" ? null : { words, now, live: stage === "playing" && current };
}

function Game({ game }: { readonly game: GameWords }): JSX.Element {
  const { words, now, live } = game;
  return (
    <span class="olp-game">
      {words !== "" && <span>{now === "" ? words : `${words} ·`}</span>}{" "}
      {now !== "" && <span data-live={live}>{now}</span>}
    </span>
  );
}

/** Once he has points they stand alone; while he plays, over the final score expected. */
function Points({ row }: { readonly row: PlayerRow }): JSX.Element | null {
  const { scored, expected, state } = row;
  if (scored !== null)
    return (
      <span class="olp-points">
        <strong>{spanText(scored)}</strong>
        {state === "on" && expected !== null && <small>proj {spanText(expected)}</small>}
      </span>
    );
  if (expected === null) return null;
  return (
    <span class="olp-points" data-proj>
      <span>{spanText(expected)}</span> <small>proj</small>
    </span>
  );
}

/** The leagues he is in, each a way to that league's lineup, under a line that says how many. */
function Leagues(props: { readonly row: PlayerRow; readonly game: GameWords | null }): JSX.Element {
  const { row, game } = props;
  return (
    <details class="olp-leagues">
      <summary>
        <span class="olp-held">
          {game !== null && <Game game={game} />}{" "}
          <span>
            {heldText(row)}
            {row.against.length > 0 && <b> · Against you in {row.against.length}</b>}
          </span>
        </span>
      </summary>
      <ul>
        {PARTS.flatMap(([part, words]) =>
          row[part].map((league) => (
            <li key={`${part} ${leagueKey(league)}`}>
              <a href={SITE_PATH(league)}>{league.name}</a>: {words}
            </li>
          )),
        )}
      </ul>
    </details>
  );
}

/** With one league there is nothing to open: its line is only his game. */
export function Row(props: { readonly row: PlayerRow; readonly oneLeague: boolean }): JSX.Element {
  const { row, oneLeague } = props;
  const { player } = row;
  const { seat, current, position, team, injury } = player;
  const game = gameOf(seat, current);
  // An injury tag is about a choice that has passed once his game is on.
  const tag = seat === null || seatStage(seat) === "before" ? injury : null;
  return (
    <li class="olp-row ot-taps" data-bare={oneLeague && game === null}>
      <PicturesFrom platform={row.platform}>
        <Tap player={tapped(row)} />
      </PicturesFrom>
      <span class="olp-words">
        <strong>{player.name}</strong>{" "}
        <PlayerMeta player={{ position, team, injury: tag }} beside={player.name} short />
      </span>
      <Points row={row} />
      {!oneLeague ? (
        <Leagues row={row} game={game} />
      ) : (
        game !== null && (
          <span class="olp-held">
            <Game game={game} />
          </span>
        )
      )}
    </li>
  );
}
