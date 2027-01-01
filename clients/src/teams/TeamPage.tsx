/** One club: its name on its color, the games ahead, the chart by position and the
 * defense. What is read is what the server holds; nothing here says who is better. */
import type { JSX } from "preact";

import type { NflTeamOut } from "../core/api.gen";
import { teamWash } from "../ui/team-colors";
import { type Club } from "./clubs";
import { ClubLogo } from "./ClubLogo";
import { DepthRow, type LeagueView } from "./DepthRow";
import { OffSeason } from "./OffSeason";
import { YOURS } from "./owners";
import { GROUP_TITLES, kickoffWords, opponentWords, readWords } from "./words";

export interface Rosters extends LeagueView {
  readonly defense: (team: string, defenseId: string | null) => string | null;
}

export function ClubHeader(props: { readonly club: Club }): JSX.Element {
  const { club } = props;
  return (
    <>
      <a class="ont-back" href="#">
        All teams
      </a>
      <div class="ont-head" style={{ "--team": teamWash(club.code) }}>
        <ClubLogo code={club.code} />
        <h2>
          <small>{club.city}</small> {club.name}
        </h2>
        <p>{club.division}</p>
      </div>
    </>
  );
}

function Games(props: { readonly team: NflTeamOut }): JSX.Element | null {
  const { games, bye } = props.team;
  if (games.length === 0 && bye === null) return null;
  return (
    <section class="ots-card ont-games" aria-labelledby="ont-games-title">
      <h2 id="ont-games-title">Next games</h2>
      {games.length > 0 && (
        <ul>
          {games.map((game) => (
            <li key={game.week}>
              <span>Week {game.week}</span>
              <b>{opponentWords(game)}</b>
              <span>{kickoffWords(game.kickoff)}</span>
            </li>
          ))}
        </ul>
      )}
      {bye !== null && <p class="otl-note">Bye: week {bye}</p>}
      <a class="ont-full" href={`/app/schedule/#team/${props.team.team}`}>
        Every week's schedule
      </a>
    </section>
  );
}

function Defense(props: {
  readonly club: Club;
  readonly team: NflTeamOut;
  readonly rosters: Rosters | null;
}): JSX.Element {
  const owner = props.rosters?.defense(props.club.code, props.team.defenseId) ?? null;
  return (
    <section class="ots-card ont-group" aria-labelledby="ont-def-title">
      <h2 id="ont-def-title">Defense</h2>
      <ul>
        <li class="ont-row">
          <span class="ont-who">
            <strong>{props.club.name} defense</strong>
          </span>
          {owner !== null && (
            <span class="ont-owner" data-mine={owner === YOURS ? "true" : undefined}>
              {owner}
            </span>
          )}
        </li>
      </ul>
    </section>
  );
}

export function TeamPage(props: {
  readonly club: Club;
  readonly team: NflTeamOut;
  readonly rosters: Rosters | null;
  /** Why the rosters couldn't be read, when a league is chosen. */
  readonly rostersProblem: string | null;
  readonly now: number;
}): JSX.Element {
  const { club, team, rosters } = props;
  const first = team.games[0];
  const next = first === undefined ? null : opponentWords(first);
  return (
    <>
      <Games team={team} />
      <p class="otl-note ont-read">{readWords(team.readAt, props.now)}</p>
      {props.rostersProblem !== null && (
        <p class="otl-note" role="status">
          Who has each player can't be read: {props.rostersProblem}
        </p>
      )}
      {team.offSeason && <OffSeason found={team.offSeason} team={club.code} league={rosters} />}
      {team.positions.map((group) => (
        <section
          key={group.position}
          class="ots-card ont-group"
          aria-labelledby={`ont-${group.position}`}
        >
          <h2 id={`ont-${group.position}`}>{GROUP_TITLES[group.position]}</h2>
          {group.players.length === 0 ? (
            <p class="otl-note">Nobody is listed here.</p>
          ) : (
            <ol>
              {group.players.map((player) => (
                <DepthRow
                  key={player.playerId}
                  player={player}
                  position={group.position}
                  team={club.code}
                  next={next}
                  league={rosters}
                />
              ))}
            </ol>
          )}
          {group.position === "RB" && (
            <p class="ot-next">
              <a class="ot-next-how" href="/app/handcuffs/">
                Every team's backup running back
              </a>
            </p>
          )}
        </section>
      ))}
      {team.positions.length > 0 && <Defense club={club} team={team} rosters={rosters} />}
      {team.positions.length > 0 && (
        <p class="ot-next">
          <a class="ot-next-how" href={`/app/today/?view=depth&club=${club.code}&days=30`}>
            Moved this month on this chart
          </a>
        </p>
      )}
    </>
  );
}
