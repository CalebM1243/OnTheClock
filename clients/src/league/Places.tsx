/**
 * "Where you may finish" (issue #2306): each team's chance of ending the regular season at
 * each place, from the same made-up seasons as the playoff odds.
 */
import type { JSX } from "preact";

import type { OddsTeamOut, PlayoffOdds as Odds } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { teamLabel } from "./names";
import { percent } from "./oddsChart";

/** Under this a chance is only "under 1%": the seasons are too few to say more. */
const SHOWN = 0.01;

const words = (chance: number): string => (chance < SHOWN ? "under 1%" : percent(chance));

/** How many of the best seeds rest in the first playoff week. */
export function byes(playoffTeams: number): number {
  let size = 1;
  while (size < playoffTeams) size *= 2;
  return size - playoffTeams;
}

/** The likeliest place, 1 for first; the better of two as likely. */
export function likeliest(places: readonly number[]): number {
  return places.indexOf(Math.max(...places)) + 1;
}

const expected = (team: OddsTeamOut): number =>
  team.places.reduce((sum, chance, at) => sum + chance * (at + 1), 0);

/** The line drawn after a column: after the playoff places, or after the weeks off. */
function lineAfter(place: number, playoffTeams: number): "playoffs" | "rest" | undefined {
  if (place === playoffTeams) return "playoffs";
  return place === byes(playoffTeams) ? "rest" : undefined;
}

interface Props {
  readonly odds: Odds;
  /** Whose row is shown first; null while no team is known or picked. */
  readonly team: number | null;
}

export function Places(props: Props): JSX.Element | null {
  const { odds, team } = props;
  const count = odds.teams.length;
  // Once the regular season is over the real table stands on Standings. A server from
  // before the places were counted sends none.
  if (!odds.inSeason || odds.bracket) return null;
  if (count === 0 || !odds.teams.every((t) => t.places?.length === count)) return null;
  const chosen = odds.teams.find((t) => t.team === team);
  const who =
    chosen === undefined
      ? "each team"
      : team === odds.mine
        ? "you"
        : teamLabel(odds.teamNames, chosen.team);
  return (
    <section class="ots-card" aria-labelledby="otl-places-title">
      <h2 id="otl-places-title">Where {who} may finish</h2>
      {chosen !== undefined && <Own places={chosen.places} />}
      <Grid odds={odds} />
      <LastRace odds={odds} />
      <p class="otl-note">
        Places are at the end of the regular season, before the playoffs.{" "}
        {odds.playoffTeams < count && "The solid line is after the last playoff place. "}
        {byes(odds.playoffTeams) > 0 && "The dashed line is after the last place with a week off."}
      </p>
    </section>
  );
}

/** One team's likeliest place in large type, then every place as a bar. */
function Own(props: { readonly places: readonly number[] }): JSX.Element {
  const best = likeliest(props.places);
  const most = Math.max(...props.places);
  return (
    <>
      <p class="otl-places-big">
        <strong>{ordinal(best)}</strong> is the likeliest, {words(most)}
      </p>
      <ol class="otl-places-bars">
        {props.places.map((chance, at) => (
          <li key={at}>
            <span>{ordinal(at + 1)}</span>
            <span aria-hidden="true">
              <i style={{ width: `${((chance / most) * 100).toFixed(1)}%` }} />
            </span>
            <span>{words(chance)}</span>
          </li>
        ))}
      </ol>
    </>
  );
}

function Grid(props: { readonly odds: Odds }): JSX.Element {
  const { odds } = props;
  const places = odds.teams.map((_, at) => at + 1);
  const rows = [...odds.teams].sort((a, b) => expected(a) - expected(b) || a.team - b.team);
  return (
    <div class="otl-places-scroll" role="region" aria-label="Chance of each place" tabIndex={0}>
      <table class="otl-places-grid">
        <caption class="otl-sr">Each team's chance of each final place, in percent</caption>
        <thead>
          <tr>
            <th scope="col">
              <span class="otl-sr">Team</span>
            </th>
            {places.map((place) => (
              <th key={place} scope="col" data-line={lineAfter(place, odds.playoffTeams)}>
                {place}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((team) => (
            <Row key={team.team} odds={odds} team={team} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Row(props: { readonly odds: Odds; readonly team: OddsTeamOut }): JSX.Element {
  const { odds, team } = props;
  const name = teamLabel(odds.teamNames, team.team);
  return (
    <tr data-mine={team.team === odds.mine || undefined}>
      <th scope="row">{name}</th>
      {team.places.map((chance, at) => (
        <td
          key={at}
          data-line={lineAfter(at + 1, odds.playoffTeams)}
          style={{ "--share": chance.toFixed(3) }}
        >
          <span aria-hidden="true">{chance < SHOWN ? "" : percent(chance).replace("%", "")}</span>
          <span class="otl-sr">
            {name}, {ordinal(at + 1)} place, {words(chance)}
          </span>
        </td>
      ))}
    </tr>
  );
}

/** The three likeliest to end last, and you where you aren't one of them. */
function LastRace(props: { readonly odds: Odds }): JSX.Element {
  const { odds } = props;
  const last = (team: OddsTeamOut): number => team.places.at(-1) ?? 0;
  const ranked = [...odds.teams].sort((a, b) => last(b) - last(a) || a.team - b.team);
  const shown = ranked.filter((t, at) => at < 3 || t.team === odds.mine);
  return (
    <>
      <h3>The race for last</h3>
      <ul class="otl-places-last">
        {shown.map((team) => (
          <li key={team.team}>
            <span>{team.team === odds.mine ? "You" : teamLabel(odds.teamNames, team.team)}</span>
            <span class="otl-fig-num">{words(last(team))}</span>
          </li>
        ))}
      </ul>
    </>
  );
}
