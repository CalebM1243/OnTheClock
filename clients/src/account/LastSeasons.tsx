/** "ESPN leagues kept for next season": each league as its last season ended, to delete alone
 * (issue #3044). Nothing while there is none. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { LastSeasonOut } from "../core/api.gen";
import { dayText, deleteLastSeason, loadLastSeasons, type AccountFetch } from "./load";

export function LastSeasons(props: {
  readonly serverUrl: string;
  readonly fetch: AccountFetch;
  readonly token: string;
  readonly onChange: () => void;
}): JSX.Element | null {
  const { serverUrl, fetch, token } = props;
  const [leagues, setLeagues] = useState<readonly LastSeasonOut[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [said, setSaid] = useState<{ readonly text: string; readonly bad: boolean } | null>(null);
  useEffect(() => {
    let live = true;
    void loadLastSeasons(fetch, serverUrl, token).then((result) => {
      if (!live) return;
      // A failed read shows nothing: what is kept is still counted above.
      if (result.kind === "ok") setLeagues(result.leagues);
    });
    return () => {
      live = false;
    };
  }, []);
  const remove = (league: LastSeasonOut): void => {
    setBusy(league.league);
    setSaid(null);
    void deleteLastSeason(fetch, serverUrl, token, league.league).then((result) => {
      setBusy(null);
      if (result.kind !== "deleted") {
        const why = result.kind === "problem" ? result.message : "Reload the page and sign in.";
        setSaid({ text: why, bad: true });
        return;
      }
      setLeagues((now) => now.filter((l) => l !== league));
      setSaid({ text: `${league.name} is deleted.`, bad: false });
      props.onChange(); // the counts above
    });
  };
  if (leagues.length === 0 && said === null) return null;
  return (
    <section class="ots-card" aria-labelledby="ota-last">
      <h2 id="ota-last">ESPN leagues kept for next season</h2>
      <p>
        Your league as its season ended, so you can still practice against it. A new season's league
        takes its place.
      </p>
      {leagues.length > 0 && (
        <ul class="ots-notes">
          {leagues.map((league) => (
            <li key={league.league}>
              {league.name}, {league.season}, read {dayText(league.readAt)}.{" "}
              <button
                type="button"
                disabled={busy !== null}
                aria-label={`Delete ${league.name}`}
                onClick={() => remove(league)}
              >
                {busy === league.league ? "Deleting…" : "Delete"}
              </button>
            </li>
          ))}
        </ul>
      )}
      {said !== null && (
        <p class={said.bad ? "otd-problem" : "ots-meaning"} role={said.bad ? "alert" : "status"}>
          {said.text}
        </p>
      )}
    </section>
  );
}
