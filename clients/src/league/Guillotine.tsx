/** A guillotine league on the Waivers tab: the weeks left, and every team still in with
 * its money and waiver rank. */
import type { JSX } from "preact";

import type { Guillotine } from "../core/api.gen";

export function GuillotineSection(props: { readonly league: Guillotine }): JSX.Element {
  const { league } = props;
  return (
    <section class="ots-card" aria-labelledby="otl-guillotine-title">
      <h2 id="otl-guillotine-title" data-page-heading>
        {league.over
          ? "The season is over"
          : league.usesFaab && !league.youAreOut
            ? "What the others can bid"
            : "The teams still in"}
      </h2>
      <p>
        {!league.over &&
          (league.weeksLeft === 1
            ? "This is the last week. "
            : `${league.weeksLeft} weeks to play, through week ${league.finalWeek}. `)}
        {league.over
          ? `${league.teamsOut} out.`
          : `${league.teams.length} still in, ${league.teamsOut} out so far.`}
        {league.youAreOut &&
          (league.outWeek === null
            ? " Your team counts as out: its roster is empty, and the league's site didn't say otherwise."
            : ` Your team went out in week ${league.outWeek}.`)}
      </p>
      <table class="otl-table">
        <thead>
          <tr>
            <th scope="col">Team</th>
            {league.usesFaab && <th scope="col">Money left</th>}
            <th scope="col">Waiver rank</th>
          </tr>
        </thead>
        <tbody>
          {league.teams.map((team, i) => (
            <tr key={i}>
              <td>
                {team.name}
                {team.mine && " (you)"}
              </td>
              {league.usesFaab && (
                <td class="num">{team.budgetLeft === null ? "unknown" : `$${team.budgetLeft}`}</td>
              )}
              <td class="num">{team.waiverRank ?? "unknown"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
