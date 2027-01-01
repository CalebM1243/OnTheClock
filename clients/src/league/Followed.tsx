/**
 * "Players you follow" on Waivers: a slim row for each, saying where he is, the free ones
 * first. It is read with the page, so the page's height is settled once its answers are in.
 * With nobody followed there is no card. Following is done in a player's view.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { FollowedPlayer } from "../core/api.gen";
import { asShown, shownPoints } from "./counted";
import type { Asking } from "./find-player";
import { keptFollowed, loadFollowed, onFollowed, setFollowed } from "./followed-load";
import { dayAndTime } from "./move-row";
import { Half } from "./PlayerRow";

/** Where he is, in one line. */
export function whereWords(row: FollowedPlayer): string {
  if (!row.listed) return "Not listed now";
  if (row.status === "taken") return row.owner === null ? "On another team" : `On ${row.owner}`;
  if (row.addable === "now") return "Free now";
  if (row.addable === "no") return "Can't be added today";
  if (row.addable === "unknown") return "Check that he isn't on waivers";
  if (row.addable !== "claim") return "Free";
  const runs = row.claimRuns === undefined ? "" : dayAndTime(row.claimRuns, Date.now());
  return runs === "" ? "On waivers" : `On waivers until ${runs}`;
}

/** Those who can be added now first, then the other free ones, then the rest, each group
 * in the order followed. */
export function inOrder(rows: readonly FollowedPlayer[]): readonly FollowedPlayer[] {
  const rank = (row: FollowedPlayer): number => {
    if (row.status !== "free") return 2;
    return row.addable === "now" ? 0 : 1;
  };
  return [...rows].sort((a, b) => rank(a) - rank(b));
}

/** His points this week; for a player who isn't listed, the way to take him off. */
function End(props: {
  readonly row: FollowedPlayer;
  readonly asking: Asking;
  readonly onFailed: (why: string | null) => void;
}): JSX.Element {
  const { row, asking } = props;
  const { name, playerId } = row.player;
  if (!row.listed) {
    return (
      <button
        type="button"
        class="ot-btn"
        aria-label={`Unfollow ${name}`}
        onClick={() => void setFollowed(asking, playerId, false).then(props.onFailed)}
      >
        Unfollow
      </button>
    );
  }
  return (
    <span class="otl-slim-plain">
      <span class="otl-slim-figs">
        <span class="otl-slim-pts">{shownPoints(asShown(row.player)).toFixed(1)}</span>
      </span>
      <span class="ot-sr"> points this week</span>
    </span>
  );
}

function useFollowed(asking: Asking): readonly FollowedPlayer[] {
  const [, setChanged] = useState(0);
  useEffect(() => {
    const stop = onFollowed(() => setChanged((n) => n + 1));
    void loadFollowed(asking);
    return stop;
  }, [asking.serverUrl, asking.token, asking.leagueId, asking.username]);
  return keptFollowed(asking)?.players ?? [];
}

export function Followed(props: { readonly asking: Asking }): JSX.Element | null {
  const rows = useFollowed(props.asking);
  const [failed, setFailed] = useState<string | null>(null);
  if (rows.length === 0) return null;
  return (
    <section class="ots-card otl-free" aria-labelledby="otl-followed-title">
      <h2 id="otl-followed-title">Players you follow</h2>
      {failed !== null && (
        <p class="otl-free-lead" role="alert">
          {failed}
        </p>
      )}
      <ol class="otl-jobs">
        {inOrder(rows).map((row) => (
          <li key={row.player.playerId} class="otl-advice otl-slim">
            <div class="otl-slim-row">
              <Half player={row.player} text={row.player.name} note={whereWords(row)} />
              <End row={row} asking={props.asking} onFailed={setFailed} />
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
