/** The League page's news alerts card (see `news-alerts.ts`). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { WaiverAdvice, WaiverAlert, WaiverMove } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { Icon } from "../site/Icon";
import { about } from "./counted";
import { Half, PlayerRow, type RowTag } from "./PlayerRow";
import {
  actionText,
  cleared,
  isNew,
  loadSeen,
  saveSeen,
  stakeOf,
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
  readonly onOpenTab?: ((id: string) => void) | undefined;
  /** What else was checked and needs nothing, said in the same card. */
  readonly also?: string | null;
}): JSX.Element {
  const { onOpenTab } = props;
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
      <ul class="otl-jobs otl-alert-list">
        {advice.alerts.map((alert) => (
          <AlertItem
            key={alert.player.playerId}
            alert={alert}
            fresh={isNew(alert, before)}
            benched={!advice.starters.includes(alert.player.playerId)}
            moves={advice.moves}
            addsOff={advice.addsOff === true}
            onOpenTab={onOpenTab}
          />
        ))}
        {back.map((p) => (
          <li key={p.playerId} class="otl-advice otl-row">
            <PlayerRow
              first={<Half player={p} text={p.name} marks={[NEW]} />}
              by={["No longer on the injury report: back to a full week."]}
            />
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

const RISING: RowTag = { short: "Rising" };
const NEW: RowTag = { short: "New" };

function AlertItem(props: {
  readonly alert: WaiverAlert;
  readonly fresh: boolean;
  readonly benched: boolean;
  readonly moves: readonly WaiverMove[];
  /** Nobody can be added here, so no row speaks of a pickup, not even of there being none. */
  readonly addsOff: boolean;
  readonly onOpenTab?: ((id: string) => void) | undefined;
}) {
  const { alert, benched, moves, onOpenTab } = props;
  const added = alert.kind === "rising" ? alert.player : alert.replacement?.add;
  const listed = moves.find((move) => move.add.playerId === added?.playerId);
  const marks = [...(alert.kind === "rising" ? [RISING] : []), ...(props.fresh ? [NEW] : [])];
  return (
    <li class="otl-advice otl-row">
      <PlayerRow
        first={
          <Half
            player={alert.player}
            text={alert.player.name}
            note={about(alert.player)}
            marks={marks}
          />
        }
        {...stakeOf(alert)}
        by={[
          onLineupTab(alert) ? (
            <LineupLink onOpenTab={onOpenTab} />
          ) : (
            <>
              {actionText(alert, benched, moves.length > 0, listed !== undefined, props.addsOff)}{" "}
              {listed !== undefined && <SeeMove playerId={listed.add.playerId} />}
            </>
          ),
        ]}
      />
    </li>
  );
}

/** The id of a move's row on the page, for the links to it. */
export const moveId = (playerId: string): string => `otl-move-${playerId}`;

/** Takes the reader to the move in the card below instead of saying it twice. */
function SeeMove(props: { readonly playerId: string }): JSX.Element {
  const go = (): void => {
    const row = document.getElementById(moveId(props.playerId));
    row?.scrollIntoView?.({ block: "center" });
    row?.focus({ preventScroll: true });
  };
  return (
    <button type="button" class="otl-textlink" onClick={go}>
      See the move
    </button>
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
.ots-frame .otl-textlink { position: relative; padding: 0; border: 0; background: none; color: var(--ot-link); font: inherit; text-decoration: underline; cursor: pointer; }
.ots-frame .otl-textlink::after { content: ""; position: absolute; inset: -13px 0; }
.otl-new-count { margin-left: 8px; color: var(--ot-muted); font-family: var(--ot-font); font-size: var(--ot-text-sm); font-weight: 600; }
/* The full-width card above the moves: two alerts to a line where there is room. */
@media (min-width: 1200px) {
  .otl-wv-head .otl-alert-list { display: grid; grid-template-columns: 1fr 1fr; column-gap: var(--ot-space-8); }
  .otl-wv-head .otl-alert-list > li:nth-child(2) { border-top: 0; padding-top: 0; }
}
`;
