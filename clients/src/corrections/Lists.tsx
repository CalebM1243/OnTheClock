/** The corrected players, and what the week's corrections did to your own leagues. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { CorrectedPlayer, EspnLeagueChanges } from "../core/api.gen";
import { loadUserLeagues } from "../league/load";
import { Tap } from "../player/Tap";
import { loadEspnChanges, loadMatchupChange, type Asking } from "./load";
import { espnPlayerLine, espnWords, matchupWords, pointsLine, statLines } from "./words";

export function Players({
  players,
}: {
  readonly players: readonly CorrectedPlayer[];
}): JSX.Element {
  return (
    <section class="ots-card osc-card" aria-labelledby="osc-all-title">
      <h2 id="osc-all-title">Everyone</h2>
      <ul class="osc-players">
        {players.map((player) => (
          <li key={player.playerId} class="ot-taps">
            <Tap player={player} />
            <span class="osc-who">
              <strong class="ot-keep">{player.name}</strong>
              <small>
                <span class="op-pos" data-pos={player.position}>
                  {player.position}
                </span>{" "}
                {player.team}
              </small>
              {statLines(player).map((line) => (
                <span key={line} class="osc-stat">
                  {line}
                </span>
              ))}
              <span class="osc-points">{pointsLine(player)}</span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The most of your leagues looked at. */
export const MOST_LEAGUES = 10;

interface Mine {
  readonly leagueId: string;
  readonly name: string;
  readonly words: string;
}

type Found =
  | { readonly key: string; readonly mine: readonly Mine[]; readonly unread: number }
  | { readonly key: string; readonly mine: null };

async function yours(from: Asking, username: string, week: number, key: string): Promise<Found> {
  const listed = await loadUserLeagues(from.fetch, from.serverUrl, from.token, username);
  if (listed.kind !== "ok") return { key, mine: null };
  const asked = await Promise.all(
    listed.leagues.slice(0, MOST_LEAGUES).map(async (league) => {
      const read = await loadMatchupChange(from, league.leagueId, username, week);
      return { league, read };
    }),
  );
  return {
    key,
    // A league with no team of yours answers "problem" too; only real changes are listed.
    unread: asked.filter((a) => a.read.kind !== "ok").length,
    mine: asked.flatMap(({ league, read }) =>
      read.kind === "ok" && read.value.changed
        ? [{ leagueId: league.leagueId, name: league.name, words: matchupWords(read.value) }]
        : [],
    ),
  };
}

export function YourLeagues(
  props: Asking & { readonly username: string; readonly week: number },
): JSX.Element {
  const { serverUrl, token, fetch, username, week } = props;
  const [found, setFound] = useState<Found | null>(null);
  const [attempt, setAttempt] = useState(0);
  const key = `${username} ${week} ${attempt}`;
  useEffect(() => {
    let live = true;
    void yours({ serverUrl, token, fetch }, username, week, key).then((read) => {
      if (live) setFound(read);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, token, fetch, key]);
  return (
    <section class="ots-card osc-card" aria-labelledby="osc-yours-title">
      <h2 id="osc-yours-title">Your leagues</h2>
      <YourBody
        found={found?.key === key ? found : null}
        onRetry={() => setAttempt((n) => n + 1)}
      />
    </section>
  );
}

function YourBody(props: {
  readonly found: Found | null;
  readonly onRetry: () => void;
}): JSX.Element {
  const { found } = props;
  if (found === null) return <p role="status">Checking your matchups…</p>;
  if (found.mine === null || (found.unread > 0 && found.mine.length === 0)) {
    return (
      <>
        <p>We couldn't check all your leagues.</p>
        <button type="button" class="ot-btn" onClick={props.onRetry}>
          Try again
        </button>
      </>
    );
  }
  if (found.mine.length === 0) return <p>No correction changed a score of yours.</p>;
  return (
    <ul class="osc-mine">
      {found.mine.map((league) => (
        <li key={league.leagueId}>
          <strong>{league.name}</strong>
          <p>{league.words}</p>
        </li>
      ))}
    </ul>
  );
}

/** What ESPN changed in your ESPN leagues (#2270); nothing where there is nothing, and
 * nothing where the server can't say (the page's own list has its own words). */
export function EspnChanges({ serverUrl, token, fetch }: Asking): JSX.Element | null {
  const [leagues, setLeagues] = useState<readonly EspnLeagueChanges[]>([]);
  useEffect(() => {
    let live = true;
    void loadEspnChanges({ serverUrl, token, fetch }).then((read) => {
      if (live && read.kind === "ok") setLeagues(read.value);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, token, fetch]);
  if (leagues.length === 0) return null;
  return (
    <section class="ots-card osc-card" aria-labelledby="osc-espn-title">
      <h2 id="osc-espn-title">Changed on ESPN</h2>
      <ul class="osc-mine">
        {leagues.map((league) => (
          <li key={league.leagueId}>
            <strong>{league.name ?? "Your ESPN league"}</strong>
            {league.changes.map((change) => (
              <div key={`${change.week}-${change.home.name}`}>
                <p>{espnWords(change)}</p>
                {change.players.map((player) => (
                  <p key={`${player.name}-${player.before}`} class="osc-stat">
                    {espnPlayerLine(player)}
                  </p>
                ))}
              </div>
            ))}
          </li>
        ))}
      </ul>
    </section>
  );
}
