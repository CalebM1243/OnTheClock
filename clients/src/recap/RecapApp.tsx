/**
 * A week recap someone sent as a link (`/app/recap/?id=…`, issue #2151): open to anyone,
 * with no account. Team names were typed by other people: they are shown as text.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { SharedRecap } from "../core/api.gen";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SiteFooter } from "../ui/SiteNav";
import { loadShared, type LoadedRecap, type RecapFetch } from "./load";

export const GONE = "This recap isn't here any more.";

export function RecapApp(props: {
  readonly serverUrl: string;
  readonly fetch: RecapFetch;
  readonly id: string;
}): JSX.Element {
  const [loaded, setLoaded] = useState<LoadedRecap | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadShared(props.fetch, props.serverUrl, props.id).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, props.id, attempt]);
  const week = loaded?.kind === "ok" ? loaded.recap.week : null;
  const league = loaded?.kind === "ok" ? loaded.recap.leagueName : null;
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        title="Week recap"
        heading={week === null ? "Week recap" : `Week ${week} recap`}
        line={league ?? undefined}
      />
      <div class="ots-page">
        <Shown loaded={loaded} onRetry={() => setAttempt((n) => n + 1)} />
        <p class="otx-made">
          Made with <a href="/app/">Handcuff</a>, a free fantasy football helper.
        </p>
      </div>
      <SiteFooter from="recap" />
    </div>
  );
}

function Shown(props: {
  readonly loaded: LoadedRecap | null;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <p class="ots-status">Loading…</p>;
  if (loaded.kind === "gone") return <p class="ots-card">{GONE}</p>;
  if (loaded.kind === "problem") {
    return (
      <Problem
        page
        what="this recap"
        message="It didn't load. Try again in a minute."
        onRetry={props.onRetry}
      />
    );
  }
  return <Recap recap={loaded.recap} />;
}

function Recap({ recap }: { readonly recap: SharedRecap }): JSX.Element {
  return (
    <>
      <section class="ots-card" aria-labelledby="otx-head">
        {recap.playoff && (
          <p>
            <span class="otx-tag">Playoff week</span>
          </p>
        )}
        <h2 id="otx-head">{recap.headline}</h2>
        {recap.lead && <p>{recap.lead}</p>}
      </section>
      <Results games={recap.games} />
      {recap.awards.length > 0 && (
        <section class="ots-card" aria-labelledby="otx-awards">
          <h2 id="otx-awards">Awards</h2>
          <ul class="ots-notes">
            {recap.awards.map((award) => (
              <li key={award}>{award}</li>
            ))}
          </ul>
        </section>
      )}
      <Table teams={recap.table} />
    </>
  );
}

function Results({ games }: { readonly games: SharedRecap["games"] }): JSX.Element | null {
  if (games.length === 0) return null;
  return (
    <section class="ots-card" aria-labelledby="otx-results">
      <h2 id="otx-results">Results</h2>
      <ul class="otx-games">
        {games.map((game) => (
          <li key={`${game.first} ${game.second}`}>
            <h3>{game.headline}</h3>
            <p class="otx-score">
              <span>{game.first}</span> <b>{game.firstPoints.toFixed(1)}</b>
            </p>
            <p class="otx-score">
              <span>{game.second}</span> <b>{game.secondPoints.toFixed(1)}</b>
            </p>
            <p>{game.text}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** "Up 2", "Down 1" or nothing: the change in the power ranking. */
function moved(rank: number | null, previous: number | null): string {
  if (rank === null || previous === null || rank === previous) return "";
  return previous > rank ? `Up ${previous - rank}` : `Down ${rank - previous}`;
}

function recordText(record: SharedRecap["table"][number]["record"]): string {
  if (record === null) return "";
  return `${record.wins}-${record.losses}${record.ties > 0 ? `-${record.ties}` : ""}`;
}

function Table({ teams }: { readonly teams: SharedRecap["table"] }): JSX.Element | null {
  if (teams.length === 0) return null;
  const ranked = teams.some((team) => team.rank !== null);
  return (
    <section class="ots-card" aria-labelledby="otx-table">
      <h2 id="otx-table">{ranked ? "Power rankings" : "Teams"}</h2>
      <ul class="otx-table">
        {teams.map((team, i) => (
          <li key={i}>
            {team.rank !== null && <b class="otx-place">{team.rank}</b>}
            <span class="otx-name">{team.name}</span>
            <span>{recordText(team.record)}</span>
            <span>{moved(team.rank, team.previousRank)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
