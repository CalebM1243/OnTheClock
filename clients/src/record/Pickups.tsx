/** The record page's second part (issue #2184): every advised pickup, what it gave over
 * the weeks after, and who got the player. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PickupRecordOut } from "../core/api.gen";
import { withNames } from "../player/Tap";
import type { LeagueFetch, Platform } from "../league/load";
import { loadPickups, type LoadedPickups } from "./load";
import {
  NO_PICKUPS,
  NO_PICKUP_POINTS,
  pickupHeadline,
  pickupLine,
  pickupLines,
  pickupPoints,
  pickupWho,
} from "./words";

export interface PickupsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

function List({ record }: { readonly record: PickupRecordOut }): JSX.Element {
  const { pickups, total, scored } = record;
  if (pickups.length === 0) return <p class="otrc-note">{NO_PICKUPS}</p>;
  return (
    <>
      <p class="otrc-total">{pickupHeadline(total)}</p>
      {(scored ? pickupLines(total) : [NO_PICKUP_POINTS]).map((line) => (
        <p key={line} class="otrc-note">
          {line}
        </p>
      ))}
      <ul class="otrc-swaps">
        {pickups.map((row) => (
          <li key={`${row.week}-${row.add.playerId}`}>
            <p class="otrc-line">{withNames(pickupLine(row), [row.add, row.drop])}</p>
            <span class="otrc-verdict">{pickupPoints(row)}</span>
            <p class="otrc-made">{pickupWho(row)}</p>
          </li>
        ))}
      </ul>
    </>
  );
}

export function Pickups(props: PickupsProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedPickups | null>(null);
  useEffect(() => {
    setLoaded(null);
    let live = true;
    void loadPickups(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId]);
  return (
    <section class="ots-card otrc-week otrc-pickups">
      <h2>Pickups</h2>
      {loaded === null && <p class="otrc-note">Reading your pickups…</p>}
      {loaded?.kind === "ok" && <List record={loaded.record} />}
      {loaded !== null && loaded.kind !== "ok" && (
        <p class="otrc-note">Your pickups couldn't be read. Try again in a minute.</p>
      )}
    </section>
  );
}
