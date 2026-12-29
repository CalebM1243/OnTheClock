/** The auction on the TV: every team's money and players, the player up for bids large, and
 * the last sales. Nothing on it can be pressed, and it gives no advice. */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { keepScreenOn } from "../dashboard/wakelock";
import { TvSound } from "../site/tv-sound";
import { PlayerPic } from "../ui/PlayerPic";
import {
  type Auction,
  done,
  moneyLeft,
  mostBid,
  openSpots,
  salesOf,
  teamName,
  tripOver,
  turnOf,
} from "./auction-model";
import { AUCTION_CSS } from "./auction.styles";
import { bidWords } from "./AuctionRun";
import { shortName } from "./exports";
import { clockWords, type Recess } from "./model";
import { useTime } from "./use-draft";

export interface AuctionTvProps {
  readonly auction: Auction;
  readonly now: () => number;
  readonly storage: TextStore;
}

function Block({ auction, now }: AuctionTvProps): JSX.Element {
  const time = useTime(now, auction.clock.endsAt !== null);
  const { block } = auction;
  const turn = teamName(auction, turnOf(auction));
  if (block === null) {
    return (
      <div class="oth-tv-block">
        <p class="oth-tv-name">{done(auction) ? "The auction is done" : `${turn} to name`}</p>
      </div>
    );
  }
  const { player } = block;
  return (
    <div class="oth-tv-block">
      <PlayerPic player={{ ...player, playerId: player.id }} source="sleeper" size="l" />
      <div>
        <p class="oth-tv-name">{player.name}</p>
        <p>
          {[player.position, player.team].filter(Boolean).join(" · ")} · named by {turn}
        </p>
      </div>
      {bidWords(auction, time) !== null && (
        <span class="oth-time" role="timer" aria-label="Bid clock">
          {bidWords(auction, time)}
        </span>
      )}
    </div>
  );
}

/** The last three sales, the newest first. */
function Last({ auction }: { readonly auction: Auction }): JSX.Element {
  const last = auction.sales
    .filter((sale) => !sale.kept)
    .slice(-3)
    .reverse();
  return (
    <ol class="oth-tv-last" aria-label="Last sales">
      {last.map((sale) => (
        <li key={sale.player.id}>
          <b>${sale.price}</b> {shortName(sale.player.name, sale.player.position)} to{" "}
          {teamName(auction, sale.team)}
        </li>
      ))}
    </ol>
  );
}

function Column({ auction, team }: { readonly auction: Auction; readonly team: number }) {
  const open = openSpots(auction, team);
  return (
    <section class="oth-team" data-now={turnOf(auction) === team && open > 0 ? "" : undefined}>
      <h2>{teamName(auction, team)}</h2>
      <p class="oth-money">
        <strong>${moneyLeft(auction, team)}</strong>
        <span>{open === 0 ? "Full" : `max $${mostBid(auction, team)} · ${open} open`}</span>
      </p>
      <ul>
        {salesOf(auction, team).map((sale) => (
          <li key={sale.player.id}>
            <span>{shortName(sale.player.name, sale.player.position)}</span>
            <b>${sale.price}</b>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** After a trip round the table, until the next player is named. */
function TripCard({ auction }: { readonly auction: Auction }): JSX.Element | null {
  const trip = tripOver(auction);
  if (trip === null) return null;
  const { dearest, richest, number } = trip;
  return (
    <p class="oth-trip" role="status">
      <b>Round {number}</b> Dearest: {dearest.player.name}, ${dearest.price} to{" "}
      {teamName(auction, dearest.team)}. Most money left: {teamName(auction, richest)}, $
      {moneyLeft(auction, richest)}.
    </p>
  );
}

function Away(props: { readonly recess: Recess; readonly now: () => number }): JSX.Element {
  const time = useTime(props.now, true);
  const left = Math.max(0, props.recess.until - time);
  return (
    <div class="oth-away">
      <p>{left === 0 ? "Break's over" : "Break"}</p>
      <p class="oth-away-time" role="timer" aria-label="Break left">
        {clockWords({ endsAt: null, left }, time)}
      </p>
    </div>
  );
}

/** What the sound says: the last sale, once. */
function said(auction: Auction): string | null {
  const last = auction.sales.filter((sale) => !sale.kept).at(-1);
  if (last === undefined) return null;
  return `${last.player.name} to ${teamName(auction, last.team)} for ${last.price} dollars`;
}

export function AuctionTv(props: AuctionTvProps): JSX.Element {
  const { auction, now } = props;
  useEffect(() => keepScreenOn(), []);
  // Two rows of teams.
  const columns = Math.ceil(auction.setup.teams.length / 2);
  const full = (): void => {
    void document.documentElement.requestFullscreen?.().catch(() => undefined);
  };
  return (
    <div class="oth-tv oth-tv-auction">
      <style>{AUCTION_CSS}</style>
      <div class="oth-tv-top">
        <Block {...props} />
        <Last auction={auction} />
        <TvSound storage={props.storage} said={said(auction)} />
        <button type="button" class="ot-btn" onClick={full}>
          Fill the screen
        </button>
      </div>
      <TripCard auction={auction} />
      <div class="oth-teams" style={{ "--cols": String(columns) }}>
        {auction.setup.teams.map((_, team) => (
          <Column key={team} auction={auction} team={team} />
        ))}
      </div>
      {auction.recess ? <Away recess={auction.recess} now={now} /> : null}
    </div>
  );
}
