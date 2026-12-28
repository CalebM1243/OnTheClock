/** "Fill in my players" for an ESPN keeper league before its draft: the person's own team
 * as the extension last read it. ESPN says no rounds, so they are typed in. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { EspnLeagueKept } from "../core/api.gen";
import { loadEspnLeagues, oldReadText, type LeagueFetch } from "../league/load";
import { leagueOnLeaguePage } from "../site/league-link";
import type { LeagueSetup } from "../site/league-setup";
import { MAX_CANDIDATES, type Candidate } from "./load";

interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export interface EspnAsk {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly onCandidates: (candidates: readonly Candidate[]) => void;
}

/** The ESPN league the page is about; `null` for any other. */
export function espnId(storage: Store, setup: LeagueSetup): string | null {
  try {
    const source = setup.source.kind === "typed" ? leagueOnLeaguePage(storage) : setup.source;
    return source.kind === "espn" ? source.id : null;
  } catch {
    return null;
  }
}

const candidates = (league: EspnLeagueKept): Candidate[] =>
  (league.myPlayers ?? []).slice(0, MAX_CANDIDATES).map((p) => ({ ...p, cost: "" }));

export function EspnFill(
  props: EspnAsk & {
    readonly storage: Store;
    readonly setup: LeagueSetup;
    /** The link that opened the page asked for it already. */
    readonly now: boolean;
  },
): JSX.Element | null {
  const { fetch, serverUrl, token, storage, setup } = props;
  const id = espnId(storage, setup);
  const [found, setFound] = useState<EspnLeagueKept | null>(null);
  useEffect(() => {
    setFound(null);
    if (id === null) return undefined;
    let live = true;
    void loadEspnLeagues(fetch, serverUrl, token).then((got) => {
      if (!live || got.kind !== "ok") return;
      const league = got.leagues.find((k) => k.leagueId === id);
      if (league === undefined || candidates(league).length === 0) return;
      setFound(league);
      if (props.now) props.onCandidates(candidates(league));
    });
    return () => {
      live = false;
    };
  }, [id, fetch, serverUrl, token]);
  if (found === null || found.leagueId !== id) return null;
  const old = oldReadText(found.readAt, Date.now());
  return (
    <div class="otk-fill">
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        aria-describedby="otk-fill-from"
        onClick={() => props.onCandidates(candidates(found))}
      >
        Fill in my players
      </button>
      <p id="otk-fill-from" class="otk-fill-from">
        {found.name === null ? "From your ESPN league" : `From ${found.name} on ESPN`}
      </p>
      {old === "" ? null : <p class="otk-fill-from">{old}</p>}
    </div>
  );
}
