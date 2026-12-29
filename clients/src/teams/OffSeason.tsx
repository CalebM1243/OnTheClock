/** "This off-season" on a club's page (#2716): who left, who came, the rookies and the share
 * of last season's work that is free. Facts only: nothing says who gets it. Folded to one
 * line while a season is being played. */
import type { JSX } from "preact";

import type { MoverOut, OffSeasonOut, RookieOut, SpotOut } from "../core/api.gen";
import { Tap, type TapPlayer } from "../player/Tap";
import { ClubLink } from "../site/ClubLink";
import { PlayerPic } from "../ui/PlayerPic";
import { ClubLogo } from "./ClubLogo";
import type { LeagueView } from "./DepthRow";
import { percent, workWords } from "./words";

interface Who {
  readonly playerId: string;
  readonly name: string;
  readonly position: string;
}

/** Him as the player view shows him: asked about in the league, else what this page knows. */
function tapped(who: Who, team: string, about: string, league: LeagueView | null): TapPlayer {
  const base = { name: who.name, position: who.position, team };
  const id = league?.ask({ playerId: who.playerId, espnId: null } as SpotOut) ?? null;
  if (id !== null) return { ...base, playerId: id };
  return {
    ...base,
    playerId: who.playerId,
    facts: {
      tiles: [{ name: "This off-season", value: about }],
      ways: [{ label: "See the Board", href: "/app/board/" }],
    },
  };
}

function Name(props: {
  readonly who: Who;
  readonly team: string;
  readonly about: string;
  readonly league: LeagueView | null;
}): JSX.Element {
  const { who, team } = props;
  return (
    <>
      <Tap
        player={tapped(who, team, props.about, props.league)}
        pic={
          <PlayerPic
            source="sleeper"
            player={{ playerId: who.playerId, name: who.name, position: who.position, team }}
          />
        }
      />
      <span class="ont-who">
        <strong>{who.name}</strong>
        <span class="ont-part">
          {who.position} · {props.about}
        </span>
      </span>
    </>
  );
}

/** The other club in a move: its logo and code. */
function Other(props: { readonly code: string | null }): JSX.Element {
  if (props.code === null) return <span class="ont-owner">Not signed</span>;
  return (
    <span class="ont-owner">
      <ClubLink code={props.code}>
        <span class="ont-other">
          <ClubLogo code={props.code} />
          {props.code}
        </span>
      </ClubLink>
    </span>
  );
}

function Movers(props: {
  readonly title: string;
  readonly none: string;
  readonly movers: readonly MoverOut[];
  /** Whose colors his picture takes: where he is now. */
  readonly teamOf: (mover: MoverOut) => string;
  readonly league: LeagueView | null;
}): JSX.Element {
  return (
    <div>
      <h3>{props.title}</h3>
      {props.movers.length === 0 ? (
        <p class="otl-note">{props.none}</p>
      ) : (
        <ul>
          {props.movers.map((mover) => (
            <li class="ont-row ot-taps" key={mover.playerId}>
              <Name
                who={mover}
                team={props.teamOf(mover)}
                about={workWords(mover.targetShare, mover.carryShare)}
                league={props.league}
              />
              <Other code={mover.other} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Rookies(props: {
  readonly rookies: readonly RookieOut[];
  readonly team: string;
  readonly league: LeagueView | null;
}): JSX.Element | null {
  if (props.rookies.length === 0) return null;
  return (
    <div>
      <h3>Rookies drafted</h3>
      <ul>
        {props.rookies.map((rookie) => {
          const about = `Round ${rookie.round}, pick ${rookie.pick}`;
          return (
            <li class="ont-row ot-taps" key={rookie.pick}>
              {rookie.playerId === null ? (
                <span class="ont-who">
                  <strong>{rookie.name}</strong>
                  <span class="ont-part">
                    {rookie.position} · {about}
                  </span>
                </span>
              ) : (
                <Name
                  who={{ ...rookie, playerId: rookie.playerId }}
                  team={props.team}
                  about={about}
                  league={props.league}
                />
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Body(props: {
  readonly found: OffSeasonOut;
  readonly team: string;
  readonly league: LeagueView | null;
}): JSX.Element {
  const { found, team, league } = props;
  return (
    <>
      <div class="ont-free-bar" aria-hidden="true">
        <span style={{ width: percent(found.targetsFree) }} />
      </div>
      <p>
        {percent(found.carriesFree)} of {found.season} carries are free too.
      </p>
      <div class="ont-moves">
        <Movers
          title="Gone"
          none="Nobody who had a target or a carry has left."
          movers={found.gone}
          teamOf={(m) => m.other ?? team}
          league={league}
        />
        <Movers
          title="New"
          none="Nobody with targets or carries elsewhere has arrived."
          movers={found.new}
          teamOf={() => team}
          league={league}
        />
      </div>
      <Rookies rookies={found.rookies} team={team} league={league} />
      <p class="otl-note">
        Shares are of the club's whole {found.season} season, for the club he played for then.
      </p>
      <p class="ot-next">
        <a class="ot-next-how" href="#free">
          Free work at every club
        </a>
      </p>
    </>
  );
}

export function OffSeason(props: {
  readonly found: OffSeasonOut;
  readonly team: string;
  readonly league: LeagueView | null;
}): JSX.Element {
  const { found } = props;
  const free = `${percent(found.targetsFree)} of ${found.season} targets are free`;
  if (found.inSeason) {
    return (
      <details class="ots-card ont-off">
        <summary>This off-season: {free}</summary>
        <Body {...props} />
      </details>
    );
  }
  return (
    <section class="ots-card ont-off" aria-labelledby="ont-off-title">
      <h2 id="ont-off-title">This off-season</h2>
      <p class="ont-free-words">{free}</p>
      <Body {...props} />
    </section>
  );
}
