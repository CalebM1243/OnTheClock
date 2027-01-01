/** What an auction's advice shows beside its words: the high bid, the time left as a bar, the
 * sale that just ended, and what each other team can still pay. */
import type { JSX } from "preact";
import { useRef } from "preact/hooks";

import type { SoldView, SpentView, TeamMoney } from "../core/auction-floor";
import type { OnBlockView } from "../core/view";
import { Face } from "./MyTeam";
import { BEAT, RISE, useMove } from "./motion";
import { teamWash } from "./team-colors";
import { Pos } from "./words";

/** The high bid, large: it is what changes while everyone bids. */
export function HighBid({ block }: { readonly block: OnBlockView }): JSX.Element {
  const price = useMove<HTMLElement>(`${block.playerId}|${block.bidLine}`, BEAT);
  return (
    <span class="otc-high num" data-mine={String(block.verdict === "lead")}>
      <b class="display" ref={price}>
        ${block.bid}
      </b>{" "}
      high bid <span class="otc-high-by">{block.bidBy}</span>
    </span>
  );
}

/** The time left as a bar, full at the longest wait seen for this player: a new bid gives
 * the room its seconds back, and the bar with them. The seconds are said in words above. */
export function TimeLeft({ seconds }: { readonly seconds: number | null }): JSX.Element | null {
  const longest = useRef(1);
  if (seconds === null) return null;
  longest.current = Math.max(longest.current, seconds);
  return (
    <div class="otc-block-time" data-low={String(seconds <= 10)} aria-hidden="true">
      <i style={{ "--left": seconds / longest.current }} />
    </div>
  );
}

/** Whether the latest sale is news: not one from before the player who was just up, whose
 * own sale is still on its way. */
function useNews(sale: SoldView | null, up: boolean): boolean {
  const before = useRef<string | null>(null);
  if (up) before.current = sale?.playerId ?? null;
  return sale !== null && sale.playerId !== before.current;
}

/** The last sale, in the place of the player on the block until the next one is put up. */
export function Sold(props: {
  readonly sale: SoldView | null;
  /** Nobody is up, and it is not the person's turn to put somebody up. */
  readonly waiting: boolean;
  /** Somebody is up for bids. */
  readonly up: boolean;
}): JSX.Element | null {
  const { sale, waiting } = props;
  const news = useNews(sale, props.up);
  const shown = sale !== null && waiting && news ? sale : null;
  const card = useMove<HTMLElement>(shown?.playerId ?? null, RISE);
  if (shown === null) return null;
  return <SoldCard sale={shown} card={card} />;
}

function SoldCard(props: {
  readonly sale: SoldView;
  readonly card: { current: HTMLElement | null };
}): JSX.Element {
  const { sale } = props;
  const { playerId, name, position, nflTeam } = sale;
  return (
    <section
      class="otc-card otc-card-lead otc-block otc-sold ot-taps"
      aria-label="Last sale"
      data-verdict={sale.mine ? "won" : "sold"}
      style={{ "--pick": teamWash(nflTeam) }}
      ref={props.card}
    >
      <div class="otc-card-top">
        <span class="otc-label">{sale.mine ? "Yours" : "Sold"}</span>
      </div>
      <div class="otc-best otc-lead">
        <div class="otc-lead-who">
          <Face player={{ playerId, name, position, team: nflTeam }} size="l" />
          <div class="otc-best-main">
            <span class="otc-name-line">
              <span class="otc-best-name display">{name}</span>
            </span>
            <span class="otc-best-meta">
              <Pos position={position} /> {nflTeam}
            </span>
          </div>
        </div>
        <div class="otc-block-verdict">
          {sale.price === null ? null : <b class="display num">${sale.price}</b>}
          <span>{sale.mine ? "on your team now" : `to ${sale.buyer}`}</span>
        </div>
      </div>
    </section>
  );
}

/** What a team has left to spend: the number a list of teams is read for. */
export function MoneyLeft({ money }: { readonly money: TeamMoney }): JSX.Element {
  return (
    <span class="otc-left display num">
      ${money.left}
      <span class="otc-sr"> left</span>
    </span>
  );
}

function canWords({ most, standing }: TeamMoney): string {
  if (standing === "high") return "has the high bid";
  if (most === null) return "roster full";
  return standing === "out" ? `out at $${most}` : `bids up to $${most}`;
}

/** The team's money as a bar, and the most it can bid in words. */
export function CanBid({ money }: { readonly money: TeamMoney }): JSX.Element {
  return (
    <span class="otc-can num">
      <span class="otc-can-words">{canWords(money)}</span>
      <span class="otc-can-bar" aria-hidden="true">
        <i style={{ "--left": money.share }} />
      </span>
    </span>
  );
}

/** Where the money of a finished auction went, by position, and what was never spent. */
export function SpentBar({ money }: { readonly money: SpentView | null }): JSX.Element | null {
  if (money === null) return null;
  return (
    <div class="otc-spent num">
      <b class="otc-spent-title">
        You spent ${money.spent} of ${money.budget}
      </b>
      <div class="otc-spent-bar" aria-hidden="true">
        {money.parts.map(({ position, dollars }) => (
          <i key={position} class="otc-pos" data-pos={position} style={{ flexGrow: dollars }} />
        ))}
        {money.left > 0 ? <i data-left style={{ flexGrow: money.left }} /> : null}
      </div>
      <ul>
        {money.parts.map(({ position, dollars }) => (
          <li key={position}>
            <span class="otc-pos" data-pos={position}>
              {position}
            </span>{" "}
            ${dollars}
          </li>
        ))}
        {money.left > 0 ? <li>Not spent ${money.left}</li> : null}
      </ul>
    </div>
  );
}
