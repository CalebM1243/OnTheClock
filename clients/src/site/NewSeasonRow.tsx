/** The Prep pages' league row, when its Sleeper league is over and has been renewed. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { loadChoice, validUsername, type LeagueFetch } from "../league/load";
import { goToLeague, NewSeason } from "../league/NewSeason";
import { checkRenewal, renewalSeason, type Renewal } from "../league/renewal";
import { SLEEPER_USER_KEY } from "./league-link";
import type { LeagueSetup } from "./league-setup";

export interface NewSeasonRowProps {
  readonly setup: LeagueSetup;
  readonly storage: {
    getItem(key: string): string | null;
    setItem(key: string, value: string): void;
  };
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: unknown;
}

function usernameFor(storage: NewSeasonRowProps["storage"], leagueId: string): string {
  const choice = loadChoice(storage);
  if (choice?.leagueId === leagueId) return choice.username;
  const typed = storage.getItem(SLEEPER_USER_KEY)?.trim() ?? "";
  return validUsername(typed) ? typed : "";
}

export function NewSeasonRow(props: NewSeasonRowProps): JSX.Element | null {
  const { setup, storage, serverUrl, token } = props;
  const { source } = setup;
  const id = source.kind === "sleeper" ? source.id : null;
  const username = id === null ? "" : usernameFor(storage, id);
  const [found, setFound] = useState<Renewal | null>(null);
  useEffect(() => {
    setFound(null);
    if (id === null || username === "" || !renewalSeason(Date.now())) return undefined;
    let live = true;
    void checkRenewal({
      fetch: props.fetch as LeagueFetch,
      serverUrl,
      token,
      username,
      old: {
        leagueId: id,
        name: loadChoice(storage)?.name ?? null,
        teams: setup.settingsRead ? setup.teams : null,
      },
      over: false,
    }).then((got) => {
      if (live) setFound(got);
    });
    return () => {
      live = false;
    };
  }, [id, username, token, serverUrl, props.fetch]);
  if (found === null) return null;
  return (
    <NewSeason
      found={found}
      name={null}
      plain
      listHref="/app/league/"
      onGo={(league) => goToLeague(storage, username, league, () => location.reload())}
    />
  );
}
