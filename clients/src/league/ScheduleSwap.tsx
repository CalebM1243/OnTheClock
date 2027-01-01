/** "What if": your season with every other team's schedule (issue #2302). */
import type { JSX } from "preact";

import { TeamDisc } from "../site/TeamDisc";
import { More } from "./More";
import { teamLabel, type TeamNames } from "./names";
import { schedulesFor, type Swaps } from "./schedule-swap";
import { owned, recordText, swapFinding } from "./swap-words";

interface SwapProps {
  readonly swaps: Swaps;
  readonly names?: TeamNames;
  readonly mine?: number | null | undefined;
}

export function ScheduleSwap(props: SwapProps): JSX.Element {
  const { swaps, names } = props;
  const mine = swaps.records.has(props.mine ?? NaN) ? (props.mine as number) : null;
  const told = swapFinding(swaps, mine, names);
  return (
    <div class="otl-page">
      <section class="ots-card otl-leadcard otl-wide" aria-labelledby="otl-swap-title">
        <h2 id="otl-swap-title" data-page-heading>
          What if you had another team's schedule?
        </h2>
        <p class="otw-finding">{told.first}</p>
        {told.then !== null && <p class="otw-you">{told.then}</p>}
      </section>
      {mine !== null && <YourRow swaps={swaps} names={names} mine={mine} />}
      <section class="ots-card otl-wide" aria-labelledby="otl-swap-table-title">
        <h2 id="otl-swap-table-title">Every team, every schedule</h2>
        <p class="otl-note">
          Read across: a team's record with each schedule. The bold ones are what happened.
        </p>
        <Grid swaps={swaps} names={names} mine={mine} />
        <HowItWorks swaps={swaps} />
      </section>
    </div>
  );
}

function YourRow(props: SwapProps & { readonly mine: number }): JSX.Element {
  const { swaps, names, mine } = props;
  return (
    <section class="ots-card otl-wide" aria-labelledby="otl-swap-yours-title">
      <h2 id="otl-swap-yours-title">Your record with each schedule</h2>
      <ol class="otw-yours">
        {schedulesFor(swaps, mine).map(({ owner, record }) => (
          <li key={owner} data-real={owner === mine ? "" : undefined}>
            <TeamDisc team={owner} name={teamLabel(names, owner)} size="s" />
            <span class="otw-whose">
              {owner === mine ? "Your own schedule" : teamLabel(names, owner)}
            </span>
            <strong>{recordText(record)}</strong>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Grid(props: SwapProps & { readonly mine: number | null }): JSX.Element {
  const { swaps, names, mine } = props;
  return (
    <div class="otw-scroll" role="region" aria-label="Records by schedule" tabIndex={0}>
      <table class="otw-swaps">
        <thead>
          <tr>
            <th scope="col">Team</th>
            {swaps.teams.map((owner) => (
              <th key={owner} scope="col" data-mine={owner === mine ? "" : undefined}>
                <TeamDisc team={owner} name={teamLabel(names, owner)} size="s" />
                <span class="ot-sr">{owned(teamLabel(names, owner))} schedule</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {swaps.teams.map((team) => (
            <tr key={team} data-mine={team === mine ? "" : undefined}>
              <th scope="row">
                <span class="otw-team">
                  <TeamDisc team={team} name={teamLabel(names, team)} size="s" />
                  <span class="otl-team-name">{teamLabel(names, team)}</span>
                </span>
              </th>
              {swaps.teams.map((owner) => {
                const record = swaps.records.get(team)?.get(owner);
                return (
                  <td
                    key={owner}
                    data-real={owner === team ? "" : undefined}
                    data-mine={owner === mine ? "" : undefined}
                  >
                    {record === undefined ? "" : recordText(record)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function HowItWorks(props: { readonly swaps: Swaps }): JSX.Element {
  return (
    <More label="How this works">
      <p class="otl-note">
        Each week a team keeps its own score and meets whoever the other team played. If the other
        team played this one that week, the two meet as they did. Regular season only.
        {props.swaps.median
          ? " The game against the weekly median is the same under any schedule and is counted."
          : ""}
        {props.swaps.uneven
          ? " A week in which a team had no game counts for nobody, so some records have fewer games."
          : ""}
      </p>
    </More>
  );
}
