/** The career, large numbers first. */
import type { JSX } from "preact";

import type { CareerLeague, CareerTotals, TakenPlayer } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { leagueLine, notCounted, NOTE, percent, record, seasonLine, winShare } from "./words";

export function Numbers({ totals }: { readonly totals: CareerTotals }): JSX.Element {
  const numbers = [
    ["Titles", String(totals.titles)],
    ["Record", record(totals)],
    ["Games won", percent(winShare(totals))],
    ["Playoffs", `${totals.playoffs} of ${totals.leagues}`],
    ["Seasons", String(totals.seasons.length)],
    ["Leagues", String(totals.leagues)],
  ] as const;
  return (
    <dl class="ots-card ocr-numbers">
      {numbers.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Shelf({ leagues }: { readonly leagues: readonly CareerLeague[] }): JSX.Element {
  const titles = leagues.filter((l) => l.title && (l.kind === "counted" || l.kind === "apart"));
  return (
    <section class="ots-card ocr-card" aria-labelledby="ocr-titles">
      <h2 id="ocr-titles">Titles</h2>
      {titles.length === 0 ? (
        <p>None yet.</p>
      ) : (
        <ul class="ocr-shelf">
          {titles.map((league) => (
            <li key={league.leagueId}>
              <strong>{league.season}</strong>
              <span>{league.name}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Seasons({ totals }: { readonly totals: CareerTotals }): JSX.Element | null {
  if (totals.seasons.length === 0) return null;
  return (
    <section class="ots-card ocr-card" aria-labelledby="ocr-seasons">
      <h2 id="ocr-seasons">Season by season</h2>
      <ul class="ocr-seasons">
        {totals.seasons.map((season) => (
          <li key={season.season}>
            <strong>{season.season}</strong>
            <span class="ocr-bar" aria-hidden="true">
              <span style={{ width: percent(winShare(season)) }} />
            </span>
            <span>
              {seasonLine(season)}
              {season.season === totals.best && " · best"}
              {season.season === totals.worst && " · worst"}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Taken({
  players,
}: {
  readonly players: readonly TakenPlayer[];
}): JSX.Element | null {
  if (players.length === 0) return null;
  return (
    <section class="ots-card ocr-card" aria-labelledby="ocr-taken">
      <h2 id="ocr-taken">The players you keep taking</h2>
      <ul class="ocr-taken">
        {players.map((player) => (
          <li key={player.playerId} class="ot-taps">
            <Tap player={{ ...player, team: null }} />
            <span class="ocr-who">
              <strong>{player.name}</strong>
              <small>
                {player.position === null ? "" : `${player.position} · `}drafted {player.times}{" "}
                times
              </small>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Leagues(props: {
  readonly leagues: readonly CareerLeague[];
  readonly totals: CareerTotals;
}): JSX.Element {
  const note = notCounted(props.totals);
  return (
    <section class="ots-card ocr-card" aria-labelledby="ocr-leagues">
      <h2 id="ocr-leagues">All leagues</h2>
      <table class="ocr-table">
        <thead>
          <tr>
            <th scope="col">Season</th>
            <th scope="col">League</th>
            <th scope="col">How you did</th>
          </tr>
        </thead>
        <tbody>
          {props.leagues.map((league) => (
            <tr key={league.leagueId}>
              <td>{league.season}</td>
              <th scope="row">{league.name}</th>
              <td>{leagueLine(league)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {note !== null && <p class="ocr-note">{note}</p>}
      <p class="ocr-note">{NOTE}</p>
    </section>
  );
}
