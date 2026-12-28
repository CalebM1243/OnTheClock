/** The two sides of a trade with their sums, and the way on to the trade check. */
import type { JSX } from "preact";

import type { ChartPlayer, TradeChartOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { KeepersFetch } from "../keepers/load";
import { TapName } from "../player/Tap";
import { ShareButton } from "../share/OpenShare";
import type { LeagueSetup } from "../site/league-setup";
import { leaveTrade } from "../tradecheck/carry";
import { verdict } from "../tradecheck/load";
import { total, weeksWords } from "./load";
import type { RowProps, Side } from "./Rows";
import { useCheck } from "./use";

export interface Picked {
  readonly give: readonly ChartPlayer[];
  readonly get: readonly ChartPlayer[];
  readonly onPut: RowProps["onPut"];
  readonly clear: () => void;
}

interface SidesProps {
  readonly sides: Picked;
  readonly chart: TradeChartOut;
  readonly setup: LeagueSetup;
  readonly token: string;
  readonly serverUrl: string;
  readonly fetch: KeepersFetch;
  readonly storage: TextStore;
}

function One(props: {
  readonly title: string;
  readonly side: Side;
  readonly sides: Picked;
}): JSX.Element {
  const players = props.sides[props.side];
  return (
    <div class="ottb-pick">
      <h3>{props.title}</h3>
      <ul>
        {players.map((p) => (
          <li key={p.playerId}>
            <span>
              <TapName player={p} /> <strong>{p.value}</strong>
            </span>
            <button
              type="button"
              class="ottb-drop"
              aria-label={`Remove ${p.name}`}
              onClick={() => props.sides.onPut(p, props.side)}
            >
              ×
            </button>
          </li>
        ))}
      </ul>
      {players.length === 0 && <p class="otl-note">Nobody yet.</p>}
      <p class="ottb-sum">
        Total <strong>{total(players)}</strong>
      </p>
    </div>
  );
}

/** Two thirties are not a sixty when one side fills more spots: said with the check's answer. */
function Uneven(props: SidesProps): JSX.Element | null {
  const { give, get } = props.sides;
  const uneven = give.length > 0 && get.length > 0 && give.length !== get.length;
  const ids = (players: readonly ChartPlayer[]): string[] => players.map((p) => p.playerId);
  const answer = useCheck(props, props.token, props.setup, ids(give), ids(get), uneven);
  if (!uneven) return null;
  return (
    <div class="ottb-uneven">
      <p>Two times 30 isn't 60, because a roster spot is used. Don't go by the totals alone.</p>
      {answer !== null && (
        <p>
          <strong>The trade check says: {verdict(answer.change, answer.weeksCounted)}.</strong>
        </p>
      )}
    </div>
  );
}

export function Sides(props: SidesProps): JSX.Element {
  const { give, get, clear } = props.sides;
  const any = give.length + get.length > 0;
  return (
    <section class="ots-card" aria-labelledby="ottb-trade">
      <h2 id="ottb-trade">Your trade</h2>
      <p class="otl-note">Tap Give or Get beside a player below.</p>
      <div class="ottb-two" aria-live="polite">
        <One title="You give" side="give" sides={props.sides} />
        <One title="You get" side="get" sides={props.sides} />
      </div>
      <Uneven {...props} />
      <div class="ottb-do">
        {give.length > 0 && get.length > 0 && (
          <a
            class="ot-btn"
            data-kind="primary"
            href="/app/trade-check/"
            onClick={() => leaveTrade(props.storage, { give, get })}
          >
            Check it fully
          </a>
        )}
        <ShareButton
          load={() => import("../share/TradeChartSheet").then((m) => m.TradeChartSheet)}
          sheet={{
            give,
            get,
            players: props.chart.players,
            weeks: weeksWords(props.chart.weeksCounted),
          }}
        />
        {any && (
          <button type="button" class="ot-btn" data-kind="quiet" onClick={clear}>
            Clear
          </button>
        )}
      </div>
    </section>
  );
}
