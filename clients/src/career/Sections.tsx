/** The career, large numbers first. */
import type { JSX } from "preact";

import type { CareerLeague, CareerTotals, EspnCareerLeague, TakenPlayer } from "../core/api.gen";
import { Tap } from "../player/Tap";
import {
  ESPN_HEADING,
  ESPN_UNNAMED,
  espnLine,
  espnSpan,
  espnTotals,
  SINCE,
  type EspnTitle,
} from "./espn";
import { leagueLine, notCounted, NOTE, percent, record, seasonLine, winShare } from "./words";

export function Numbers(props: {
  readonly totals: CareerTotals;
  /** Titles on ESPN, added to Sleeper's. */
  readonly espnTitles: number;
}): JSX.Element {
  const { totals, espnTitles } = props;
  const numbers = [
    ["Titles", String(totals.titles + espnTitles)],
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

export function Shelf(props: {
  readonly leagues: readonly CareerLeague[];
  readonly espn: readonly EspnTitle[];
}): JSX.Element {
  const titles = props.leagues.filter(
    (l) => l.title && (l.kind === "counted" || l.kind === "apart"),
  );
  return (
    <section class="ots-card ocr-card" aria-labelledby="ocr-titles">
      <h2 id="ocr-titles">Titles</h2>
      {titles.length === 0 && props.espn.length === 0 ? (
        <p>None yet.</p>
      ) : (
        <ul class="ocr-shelf">
          {titles.map((league) => (
            <li key={league.leagueId}>
              <strong>{league.season}</strong>
              <span>{league.name}</span>
            </li>
          ))}
          {props.espn.map((title) => (
            <li key={title.key}>
              <strong>{title.season}</strong>
              <span>
                {title.league} <small class="ocr-site">ESPN</small>
              </span>
            </li>
          ))}
        </ul>
      )}
      {props.espn.length > 0 && <p class="ocr-note">{SINCE}</p>}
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
                {player.position !== null && (
                  <span class="op-pos" data-pos={player.position}>
                    {player.position}
                  </span>
                )}{" "}
                drafted {player.times} times
              </small>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function EspnNumbers({
  leagues,
}: {
  readonly leagues: readonly EspnCareerLeague[];
}): JSX.Element {
  const totals = espnTotals(leagues);
  return (
    <section class="ots-card ocr-card" aria-labelledby="ocr-espn">
      <h2 id="ocr-espn">{ESPN_HEADING}</h2>
      <p class="ocr-headline">{record(totals)}</p>
      <p>{espnSpan(totals)}</p>
      <p class="ocr-note">Regular season only, so these aren't final records or places.</p>
    </section>
  );
}

function EspnRows({ leagues }: { readonly leagues: readonly EspnCareerLeague[] }): JSX.Element {
  return (
    <>
      {leagues.flatMap((league) =>
        league.seasons.map((season) => (
          <li key={`espn-${league.leagueId}-${season.season}`}>
            <strong>
              {league.name ?? ESPN_UNNAMED} <small class="ocr-site">ESPN</small>
            </strong>
            <span>
              {season.season} · {espnLine(season, league.leftOut)}
            </span>
          </li>
        )),
      )}
    </>
  );
}

/** Every league-season, Sleeper's and then ESPN's. `totals` is null with no Sleeper name. */
export function Leagues(props: {
  readonly leagues: readonly CareerLeague[];
  readonly totals: CareerTotals | null;
  readonly espn: readonly EspnCareerLeague[];
  /** Leagues too old to have been read. */
  readonly older: number;
  /** With no record yet, the Sleeper name each league's own link opens it as. */
  readonly linkAs: string | null;
}): JSX.Element {
  const note = props.totals === null ? null : notCounted(props.totals, props.older);
  return (
    <section class="ots-card ocr-card" aria-labelledby="ocr-leagues">
      <h2 id="ocr-leagues">All leagues</h2>
      <ul class="ocr-leagues">
        {props.leagues.map((league) => (
          <li key={league.leagueId}>
            <strong>
              {props.linkAs === null ? (
                league.name
              ) : (
                <a href={`/app/league/#week/sleeper/${league.leagueId}/${props.linkAs}`}>
                  {league.name}
                </a>
              )}
            </strong>
            <span>
              {league.season} · {leagueLine(league)}
            </span>
          </li>
        ))}
        <EspnRows leagues={props.espn} />
      </ul>
      {note !== null && <p class="ocr-note">{note}</p>}
      {props.totals !== null && <p class="ocr-note">{NOTE}</p>}
    </section>
  );
}
