/** One game: the two clubs and the score between them, how much rides on it, and your
 * starters on the left facing your opponents' on the right. */
import type { ComponentChildren, JSX } from "preact";

import type { NflGameOut } from "../core/api.gen";
import { Tap, type TapPlayer } from "../player/Tap";
import { ClubLink } from "../site/ClubLink";
import { NEAR_WORDS, type Drive } from "../league/goal-line";
import { ClubLogo } from "../teams/ClubLogo";
import { PicturesFrom } from "../ui/pics";
import type { GameRow, Man, Side } from "./model";
import { driveFor } from "./near";
import { badge, pointsLine, scoreLine, shortName, SIDES, stateLine, weightLine } from "./words";

function Club({ code }: { readonly code: string }): JSX.Element {
  return (
    <ClubLink code={code}>
      <ClubLogo code={code} />
      {code}
    </ClubLink>
  );
}

function Head({ game }: { readonly game: NflGameOut }): JSX.Element {
  const score = scoreLine(game);
  const state = stateLine(game);
  return (
    <div class="osp-head">
      <h3>
        <Club code={game.away} />
        <span class="osp-mid">
          <span class="ot-sr"> at </span>
          <span aria-hidden="true">
            {score === "" ? "at" : `${game.awayScore}–${game.homeScore}`}
          </span>
        </span>
        <Club code={game.home} />
      </h3>
      {(score !== "" || state !== "") && (
        <p class="osp-state">
          {score !== "" && <span class="ot-sr">{score}. </span>}
          {state}
        </p>
      )}
    </div>
  );
}

function Name({ name }: { readonly name: string }): JSX.Element {
  const short = shortName(name);
  if (short === name) return <strong>{name}</strong>;
  return (
    <strong>
      <span class="osp-long">{name}</span>
      <span class="osp-short">{short}</span>
    </strong>
  );
}

/** One man's row: the ring and the dot while his club has the ball. */
function Spot(props: {
  readonly man: Man;
  readonly drive: Drive | undefined;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { man, drive } = props;
  return (
    <li class="ot-taps" data-drive={drive} data-theirs={man.side === "against" || undefined}>
      {drive !== undefined && (
        <span class="ot-sr">{drive === "near" ? NEAR_WORDS : "has the ball"}</span>
      )}
      {props.children}
    </li>
  );
}

/** He is asked about in the league he was seen in. */
function asked({ player, league }: Man): TapPlayer {
  const { platform, leagueId, username } = league;
  return { ...player, at: { platform, leagueId, username: username ?? "" } };
}

function Men(props: {
  readonly side: Side;
  readonly men: readonly Man[];
  readonly many: boolean;
  readonly game: NflGameOut;
  readonly fresh: boolean;
}): JSX.Element {
  const title = SIDES.find(([side]) => side === props.side)?.[1];
  const list = props.men.filter((man) => man.side === props.side);
  return (
    <div class={`osp-side osp-${props.side}`}>
      {list.length > 0 && <h4>{title}</h4>}
      <ul class="osp-men">
        {list.map((man) => (
          <Spot key={man.key} man={man} drive={props.fresh ? driveFor(man, props.game) : undefined}>
            <PicturesFrom platform={man.league.platform}>
              <Tap player={asked(man)} />
            </PicturesFrom>
            <span class="osp-who">
              <Name name={man.player.name} />
              <small class="osp-points">{pointsLine(man.scored)}</small>
              {props.many && <small class="osp-badge">{badge(man)}</small>}
            </span>
          </Spot>
        ))}
      </ul>
    </div>
  );
}

export function Game(props: {
  readonly row: GameRow;
  /** The one to watch at its kickoff. */
  readonly top: boolean;
  /** The scores were read just now. */
  readonly fresh: boolean;
  /** "Turn this on: ...", while somebody in it is near the goal line. */
  readonly turn: string | undefined;
  /** The most expected points in any of the week's games: a full bar. */
  readonly most: number;
  /** More than one league, so each man says which. */
  readonly many: boolean;
}): JSX.Element {
  const { row, top, most, many } = props;
  const share = most > 0 ? Math.round((row.expected / most) * 100) : 0;
  return (
    <li class={top ? "ots-card osp-game osp-big" : "ots-card osp-game"} data-game={row.game.home}>
      {props.turn === undefined ? (
        top && <p class="osp-top">Watch this one</p>
      ) : (
        <p class="osp-top">{props.turn}</p>
      )}
      <Head game={row.game} />
      <div class="osp-stake">
        <span aria-hidden="true">At stake</span>
        <span class="osp-bar" role="img" aria-label={weightLine(row.men, row.expected)}>
          <span style={{ width: `${share}%` }} />
        </span>
      </div>
      <div class="osp-sides">
        <Men side="for" men={row.men} many={many} game={row.game} fresh={props.fresh} />
        <Men side="against" men={row.men} many={many} game={row.game} fresh={props.fresh} />
        {row.men.some((man) => man.side === "both") && (
          <Men side="both" men={row.men} many={many} game={row.game} fresh={props.fresh} />
        )}
      </div>
    </li>
  );
}
