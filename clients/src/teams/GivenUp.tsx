/** What this club's defense has given up to each position, in the chosen league's scoring.
 * Nothing while it can't be read, or before two finished weeks: the page stands without. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AllowedOut } from "../core/api.gen";
import { loadAllowed } from "../league/allowed-load";
import { figures, placeWords, POSITION_NAMES, restsOn } from "../league/allowed-words";
import type { LeagueFetch, Platform } from "../league/load";

export function useAllowed(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
  platform: Platform | null,
  leagueId: string | null,
): AllowedOut | null {
  const [found, setFound] = useState<AllowedOut | null>(null);
  useEffect(() => {
    setFound(null);
    if (platform === null || leagueId === null) return;
    let live = true;
    void loadAllowed(fetch, serverUrl, token, platform, leagueId).then((got) => {
      if (live && got.kind === "ok") setFound(got.found);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId]);
  return found;
}

export function GivenUp(props: {
  readonly team: string;
  readonly found: AllowedOut | null;
}): JSX.Element | null {
  const { found, team } = props;
  if (found === null || found.unread || found.early) return null;
  const rows = found.positions.flatMap((p) => {
    const row = p.defenses.find((d) => d.team === team);
    return row === undefined ? [] : [{ position: p.position, row }];
  });
  if (rows.length === 0) return null;
  return (
    <section class="ots-card ont-given" aria-labelledby="ont-given-title">
      <h2 id="ont-given-title">What this defense gives up</h2>
      <ul>
        {rows.map(({ position, row }) => (
          <li key={position}>
            <span>{POSITION_NAMES[position]}</span>
            <span>{figures(row)}</span>
            <b>{placeWords(row.place)}</b>
          </li>
        ))}
      </ul>
      <p class="otl-note">In your league's scoring. {restsOn(found.weeks)}</p>
    </section>
  );
}
