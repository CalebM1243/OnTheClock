/** The League page's news alerts card (see `news-alerts.ts`). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { WaiverAdvice, WaiverAlert, WaiverPlayer } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { Icon } from "../site/Icon";
import { Pic } from "./pics";
import {
  actionText,
  cleared,
  isNew,
  loadSeen,
  saveSeen,
  stakeText,
  statusesOf,
  type Seen,
} from "./news-alerts";

/** Where this browser keeps what it saw for the league shown (`key` per league and team). */
export interface SeenStore {
  readonly storage: TextStore;
  readonly key: string;
}

/** What the alerts' points and actions rest on, for the tab's fold. */
export const ALERTS_HOW =
  "Points are the best lineup your roster can field each week left in your league's regular season (this week alone in the playoffs), with the player as he is now against the same roster with him healthy. Injury news is the status your league's site (Sleeper or ESPN) gives the player; role changes show only as a rising add count, which only Sleeper sends. The suggested actions are not yet scored against real managers: past injury news isn't kept anywhere, so the 2027 season will score them.";

export function AlertsSection(props: {
  readonly advice: WaiverAdvice;
  readonly seen?: SeenStore | undefined;
  readonly now: number;
  readonly label: (player: WaiverPlayer) => string;
  readonly onOpenTab?: ((id: string) => void) | undefined;
  /** What else was checked and needs nothing, said in the same card. */
  readonly also?: string | null;
}): JSX.Element {
  const { label, onOpenTab } = props;
  const { advice, seen } = props;
  // The baseline is what was seen before this page opened, so an alert stays "new"
  // through auto-refreshes until the next visit.
  const [before] = useState<Seen | null>(() =>
    seen === undefined ? null : loadSeen(seen.storage, seen.key),
  );
  const storage = seen?.storage;
  const key = seen?.key;
  const { now } = props;
  useEffect(() => {
    if (storage !== undefined && key !== undefined) {
      saveSeen(storage, key, statusesOf(advice), now);
    }
    // `now` is when the answer arrived; a new clock tick alone is not a new visit.
  }, [advice, storage, key]);
  const back = cleared(advice, before);
  const fresh = advice.alerts.filter((a) => isNew(a, before)).length + back.length;
  const also = props.also ?? null;
  if (advice.alerts.length === 0 && back.length === 0) {
    return (
      <Checked
        lines={[
          advice.addsOff === true
            ? "No injury news on your roster."
            : "No injury news on your roster, and no rising free agent worth a claim.",
          ...(also === null ? [] : [also]),
        ]}
      />
    );
  }
  return (
    <section class="ots-card otl-alerts" aria-labelledby="otl-alerts-title">
      <h2 id="otl-alerts-title">
        News alerts{" "}
        {fresh > 0 && <span class="otl-new-count">{fresh} new since your last visit</span>}
      </h2>
      <ul class="otl-moves">
        {advice.alerts.map((alert) => (
          <AlertItem
            key={alert.player.playerId}
            alert={alert}
            fresh={isNew(alert, before)}
            label={label}
            benched={!advice.starters.includes(alert.player.playerId)}
            hasMoves={advice.moves.length > 0}
            addsOff={advice.addsOff === true}
            onOpenTab={onOpenTab}
          />
        ))}
        {back.map((p) => (
          <li key={p.playerId} class="otl-move otl-alert otl-alert-back">
            <strong>
              <Pic player={p} />
              {label(p)}
            </strong>
            <span class="otl-tag otl-tag-new">New</span>
            <span class="otl-why">No longer on the injury report: back to a full week.</span>
          </li>
        ))}
      </ul>
      {also !== null && <p class="otl-note">{also}</p>}
    </section>
  );
}

/** What was looked at and needs nothing, one ticked line each. */
function Checked(props: { readonly lines: readonly string[] }): JSX.Element {
  return (
    <section class="ots-card otl-alerts" aria-labelledby="otl-alerts-title">
      <h2 id="otl-alerts-title">Also checked</h2>
      <ul class="otl-checked">
        {props.lines.map((line) => (
          <li key={line}>
            <span aria-hidden="true">
              <Icon name="check" />
            </span>
            {line}
          </li>
        ))}
      </ul>
    </section>
  );
}

function AlertItem(props: {
  readonly alert: WaiverAlert;
  readonly fresh: boolean;
  readonly label: (player: WaiverPlayer) => string;
  readonly benched: boolean;
  readonly hasMoves: boolean;
  /** Nobody can be added here, so no row speaks of a pickup, not even of there being none. */
  readonly addsOff: boolean;
  readonly onOpenTab?: ((id: string) => void) | undefined;
}) {
  const { alert, fresh, label, benched, hasMoves, onOpenTab } = props;
  const status = alert.kind === "rising" ? "Rising" : (alert.player.injury ?? "");
  return (
    <li class={`otl-move otl-alert otl-alert-${alert.kind}`}>
      <strong>
        <Pic player={alert.player} />
        <span>
          {label(alert.player)} <span class="otl-tag">{status}</span>{" "}
          {fresh && <span class="otl-tag otl-tag-new">New</span>}
        </span>
      </strong>
      <span class="otl-gain" data-none={alert.pointsAtStake < 0.05}>
        {onLineupTab(alert) && alert.pointsAtStake < 0.05 ? "In your lineup" : stakeText(alert)}
      </span>
      <span class="otl-why">
        {onLineupTab(alert) ? (
          <LineupLink onOpenTab={onOpenTab} />
        ) : (
          actionText(alert, label, benched, hasMoves, props.addsOff)
        )}
      </span>
    </li>
  );
}

/** Whether all there is to say about him is on the Lineup tab: he is in the lineup the
 * person set, and the best one leaves him out. */
function onLineupTab(alert: WaiverAlert): boolean {
  return (
    alert.action === "watch" &&
    // Sent by a newer server: a best ball league has nothing to decide.
    (alert as { readonly bestBall?: boolean }).bestBall !== true &&
    !alert.inLineup &&
    alert.inSetLineup === true
  );
}

function LineupLink(props: { readonly onOpenTab: ((id: string) => void) | undefined }) {
  const { onOpenTab } = props;
  if (onOpenTab === undefined) return <>Decide on the Lineup tab</>;
  return (
    <button type="button" class="otl-textlink" onClick={() => onOpenTab("lineup")}>
      Decide on the Lineup tab
    </button>
  );
}

export const ALERTS_CSS = `
.ots-frame .ots-card .otl-window { color: var(--ot-muted); }
.ots-card .otl-heading-tags { float: right; display: flex; flex-wrap: wrap; justify-content: flex-end; gap: var(--ot-space-1); margin: 2px 0 var(--ot-space-1) var(--ot-space-2); }
.ots-card .otl-heading-tags:empty { display: none; }
.ots-card .otl-heading-tags .otl-tag { margin-left: 0; }
.ots-frame .otl-textlink { min-height: var(--ot-control); padding: 0; border: 0; background: none; color: var(--ot-link); font: inherit; text-decoration: underline; cursor: pointer; }
.otl-new-count { margin-left: 8px; padding: 2px 8px; border-radius: var(--ot-radius-pill); background: var(--ot-bad-bg); color: var(--ot-bad); font-size: var(--ot-text-sm); font-weight: 700; vertical-align: middle; }
.otl-alert-injury { border-left: 4px solid var(--ot-bad); }
.otl-alert-rising { border-left: 4px solid var(--ot-good); }
.otl-alert-back { border-left: 4px solid var(--ot-link); }
.otl-alert-rising .otl-gain { color: var(--ot-good); }
.otl-alert-injury .otl-gain { color: var(--ot-bad); }
.otl-alert .otl-gain[data-none="true"] { color: var(--ot-muted); font-weight: 600; }
/* Side by side on a phone, a long verdict squeezes the player name onto three lines. */
@media (max-width: 480px) { .otl-alert .otl-gain { grid-column: 1 / -1; text-align: left; } }
.otl-alert > strong { display: flex; align-items: center; }
.otl-alert > strong .op-lead { flex: none; }
.otl-alert > strong .otl-tag { margin-left: 0; }
.otl-tag { display: inline-block; margin-left: 6px; padding: 1px 7px; border-radius: var(--ot-radius-sm); background: var(--ot-raised); color: var(--ot-text-2); font-size: var(--ot-text-xs); font-weight: 600; vertical-align: middle; }
.otl-tag-new { background: var(--ot-accent); color: var(--ot-accent-ink); }
`;
