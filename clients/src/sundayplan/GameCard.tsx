/** One game: the two clubs and the score between them, how much rides on it, and your
 * starters on the left facing your opponents' on the right. */
import type { JSX } from "preact";

import type { NflGameOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { ClubLink } from "../site/ClubLink";
import { ClubLogo } from "../teams/ClubLogo";
import { PicturesFrom } from "../ui/pics";
import type { GameRow, Man, Side } from "./model";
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

function Men(props: {
  readonly side: Side;
  readonly men: readonly Man[];
  readonly many: boolean;
}): JSX.Element {
  const title = SIDES.find(([side]) => side === props.side)?.[1];
  const list = props.men.filter((man) => man.side === props.side);
  return (
    <div class={`osp-side osp-${props.side}`}>
      {list.length > 0 && <h4>{title}</h4>}
      <ul class="osp-men">
        {list.map((man) => (
          <li key={man.key} class="ot-taps">
            <PicturesFrom platform={man.platform}>
              <Tap player={man.player} />
            </PicturesFrom>
            <span class="osp-who">
              <Name name={man.player.name} />
              <small class="osp-points">{pointsLine(man.scored)}</small>
              {props.many && <small class="osp-badge">{badge(man)}</small>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Game(props: {
  readonly row: GameRow;
  /** The one to watch at its kickoff. */
  readonly top: boolean;
  /** The most expected points in any of the week's games: a full bar. */
  readonly most: number;
  /** More than one league, so each man says which. */
  readonly many: boolean;
}): JSX.Element {
  const { row, top, most, many } = props;
  const share = most > 0 ? Math.round((row.expected / most) * 100) : 0;
  return (
    <li class={top ? "ots-card osp-game osp-big" : "ots-card osp-game"} data-game={row.game.home}>
      {top && <p class="osp-top">Watch this one</p>}
      <Head game={row.game} />
      <div class="osp-stake">
        <span aria-hidden="true">At stake</span>
        <span class="osp-bar" role="img" aria-label={weightLine(row.men, row.expected)}>
          <span style={{ width: `${share}%` }} />
        </span>
      </div>
      <div class="osp-sides">
        <Men side="for" men={row.men} many={many} />
        <Men side="against" men={row.men} many={many} />
        {row.men.some((man) => man.side === "both") && (
          <Men side="both" men={row.men} many={many} />
        )}
      </div>
    </li>
  );
}
