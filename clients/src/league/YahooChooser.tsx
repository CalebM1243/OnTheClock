/** Choosing a league from the connected Yahoo account, or how to connect one. League names are
 * other people's text: shown as text only. */
import { AgainButton } from "../site/AgainButton";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { YahooLeagueListed } from "../core/api.gen";
import { ConnectYahoo } from "../site/ConnectYahoo";
import { Icon } from "../site/Icon";
import { KeyForm } from "../site/KeyForm";
import { plainProblem } from "../site/Problem";
import { needsYahoo } from "../site/problem-words";
import { TeamDisc } from "../site/TeamDisc";
import { loadYahooLeagues, type LeagueFetch, type LoadedYahooLeagues } from "./load";

export interface YahooChooserProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly onKey: (key: string) => void;
  readonly current: string | null;
  readonly onYahoo: (league: { readonly leagueId: string; readonly name: string }) => void;
}

/** The leagues of the connected Yahoo account, or how to connect one. */
export function YahooChooser(props: YahooChooserProps): JSX.Element {
  const { serverUrl, fetch, token } = props;
  const [found, setFound] = useState<LoadedYahooLeagues | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setFound(null);
    void loadYahooLeagues(fetch, serverUrl, token).then((result) => {
      if (live) setFound(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt]);
  if (found === null)
    return (
      <p class="ots-status" data-loading tabIndex={-1}>
        Looking for your Yahoo leagues…
      </p>
    );
  if (found.kind === "needs-key") return <KeyForm wrongKey={found.wrongKey} onKey={props.onKey} />;
  if (found.kind !== "ok") {
    if (needsYahoo(found.message)) return <ConnectFirst message={found.message} />;
    return (
      <>
        <p class="otd-problem" role="alert">
          {plainProblem(found.message).sentence}
        </p>
        <AgainButton what="Yahoo leagues" onClick={() => setAttempt((n) => n + 1)} />
      </>
    );
  }
  if (found.leagues.length === 0) {
    return (
      <p class="ots-status">
        Your Yahoo account has no football leagues this season. Come back when you&apos;ve joined
        one.
      </p>
    );
  }
  return (
    <ul class="otl-leagues" aria-label="Your Yahoo leagues">
      {found.leagues.map((league, index) => (
        <li key={league.leagueId}>
          <button
            type="button"
            aria-pressed={league.leagueId === props.current}
            onClick={() => props.onYahoo({ leagueId: league.leagueId, name: league.name })}
          >
            <TeamDisc team={index + 1} name={league.name} />
            <span class="otl-team-words">
              <span class="otl-league-name">{league.name}</span>
              <span class="otl-league-meta">{about(league)}</span>
            </span>
            <Icon name="chevron-right" />
          </button>
        </li>
      ))}
    </ul>
  );
}

function about(league: YahooLeagueListed): string {
  const teams = league.teams === null ? "" : `${league.teams} teams`;
  return [teams, league.season ?? ""].filter((part) => part !== "").join(" · ");
}

function ConnectFirst(props: { readonly message: string }): JSX.Element {
  return (
    <>
      <p>
        {props.message} You sign in on Yahoo&apos;s own page, and we can only read your leagues,
        never change them.
      </p>
      <ConnectYahoo />
    </>
  );
}
