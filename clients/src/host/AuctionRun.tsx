/** Running an auction: whose turn it is to name a player, then the player, the winner and
 * the price, all from the keyboard. One person types for the room. */
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { PlayerPic } from "../ui/PlayerPic";
import { auctionCsv, drawAuction } from "./auction-exports";
import {
  type Auction,
  bid,
  change,
  changeProblem,
  done,
  moneyLeft,
  mostBid,
  name,
  openSpots,
  remove,
  type Sale,
  saleProblem,
  salesOf,
  sell,
  setMoney,
  soldTo,
  teamName,
  turnOf,
  undo,
  unname,
  winner,
} from "./auction-model";
import { AUCTION_CSS } from "./auction.styles";
import { download, seated } from "./exports";
import { PrintNote } from "../site/PrintNote";
import type { Held } from "./keep";
import { clockWords, pause, type Player } from "./model";
import { OpenFile } from "./OpenFile";
import type { Listed } from "./players";
import { Break } from "./RunView";
import { Search } from "./Search";
import { TeamPick } from "./TeamPick";
import { useTime } from "./use-draft";

export interface AuctionRunProps {
  readonly auction: Auction;
  readonly players: readonly Listed[];
  readonly now: () => number;
  readonly set: (draft: Held | null) => void;
}

/** "0:07", "Sold?" once it has run out; null with no clock. */
export function bidWords(auction: Auction, time: number): string | null {
  const { clock } = auction;
  const words = clockWords(clock, time);
  if (words === null) return null;
  if (clock.left !== null) return `${words} paused`;
  return (clock.endsAt ?? 0) <= time ? "Sold?" : words;
}

function BidClock({ auction, now }: { readonly auction: Auction; readonly now: () => number }) {
  const time = useTime(now, auction.clock.endsAt !== null);
  const words = bidWords(auction, time);
  return words === null ? null : (
    <span class="oth-time" role="timer" aria-label="Bid clock">
      {words}
    </span>
  );
}

/** A price typed for a winner. Enter sells; a sale against the rules says why. */
function Price(props: {
  readonly label: string;
  readonly start: string;
  readonly problem: (price: number) => string | null;
  readonly onPrice: (price: number) => void;
  readonly action: string;
}): JSX.Element {
  const [typed, setTyped] = useState(props.start);
  const [wrong, setWrong] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  useLayoutEffect(() => input.current?.focus(), []);
  return (
    <form
      class="oth-row oth-price"
      onSubmit={(event) => {
        event.preventDefault();
        const price = typed.trim() === "" ? Number.NaN : Number(typed);
        const problem = props.problem(price);
        setWrong(problem);
        if (problem === null) props.onPrice(price);
      }}
    >
      <label class="oth-number">
        <span>{props.label}</span>
        <input
          ref={input}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          value={typed}
          onInput={(event) => {
            setTyped(event.currentTarget.value);
            setWrong(null);
          }}
        />
      </label>
      <button type="submit" class="ot-btn" data-kind="primary">
        {props.action}
      </button>
      {wrong !== null && (
        <p class="oth-wrong" role="alert">
          {wrong}
        </p>
      )}
    </form>
  );
}

/** A period starts the bid clock again, wherever the keyboard is. */
function useBidKey(auction: Auction, onBid: () => void): void {
  useEffect(() => {
    if (auction.block === null || auction.setup.seconds === 0) return undefined;
    const key = (event: KeyboardEvent): void => {
      if (event.key !== "." || event.ctrlKey || event.metaKey || event.altKey) return;
      event.preventDefault();
      onBid();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [auction, onBid]);
}

/** The player on the block: who won him, then for how much. */
function OnBlock(props: AuctionRunProps): JSX.Element | null {
  const { auction, set, now } = props;
  useBidKey(auction, () => set(bid(auction, now())));
  const { block } = auction;
  if (block === null) return null;
  const { player, team } = block;
  return (
    <section class="ots-card oth-block" aria-label="Up for bids">
      <div class="oth-block-who">
        <PlayerPic player={{ ...player, playerId: player.id }} source="sleeper" size="l" />
        <p>
          <strong>{player.name}</strong>
          <span>{[player.position, player.team].filter(Boolean).join(" · ")}</span>
        </p>
        <BidClock auction={auction} now={now} />
      </div>
      {team === null ? (
        <TeamPick auction={auction} onTeam={(won) => set(winner(auction, won))} />
      ) : (
        <Price
          key={team}
          label={`Price ${teamName(auction, team)} pays ($)`}
          start=""
          action="Sold"
          problem={(price) => saleProblem(auction, team, price, false)}
          onPrice={(price) => set(sell(auction, player, team, price, false))}
        />
      )}
      <div class="oth-row">
        {auction.setup.seconds > 0 && (
          <button type="button" class="ot-btn" onClick={() => set(bid(auction, now()))}>
            New bid (.)
          </button>
        )}
        {team !== null && (
          <button type="button" class="ot-btn" onClick={() => set(winner(auction, null))}>
            Another team
          </button>
        )}
        <button type="button" class="ot-btn" data-kind="quiet" onClick={() => set(unname(auction))}>
          Not up after all
        </button>
      </div>
    </section>
  );
}

/** A kept player: who, whose and for how much, with no turn passing. */
function Keeper(props: AuctionRunProps & { readonly close: () => void }): JSX.Element {
  const { auction, set } = props;
  const [player, setPlayer] = useState<Player | null>(null);
  const [team, setTeam] = useState<number | null>(null);
  return (
    <section class="ots-card oth-block" aria-label="Add a kept player">
      <h2>Kept player{player === null ? "" : `: ${player.name}`}</h2>
      {player === null && (
        <Search takenBy={takenBy(auction)} players={props.players} onPlayer={setPlayer} />
      )}
      {player !== null && team === null && <TeamPick auction={auction} onTeam={setTeam} />}
      {player !== null && team !== null && (
        <Price
          label={`Price ${teamName(auction, team)} keeps him at ($)`}
          start=""
          action="Keep"
          problem={(price) => saleProblem(auction, team, price, true)}
          onPrice={(price) => {
            set(sell(auction, player, team, price, true));
            props.close();
          }}
        />
      )}
      <button type="button" class="ot-btn" data-kind="quiet" onClick={props.close}>
        Close
      </button>
    </section>
  );
}

const takenBy =
  (auction: Auction) =>
  (playerId: string): string | null => {
    const sale = soldTo(auction, playerId);
    return sale === null ? null : teamName(auction, sale.team);
  };

/** Whose turn it is, and the search for the player they name. */
function Naming(props: AuctionRunProps): JSX.Element {
  const { auction, set, now } = props;
  const [keeping, setKeeping] = useState(false);
  const search = useRef<HTMLDivElement>(null);
  const turn = turnOf(auction);
  // Back here after a sale, the next name is typed straight away.
  useLayoutEffect(() => {
    if (!keeping) search.current?.querySelector("input")?.focus();
  }, [keeping, auction.sales.length]);
  if (keeping) return <Keeper {...props} close={() => setKeeping(false)} />;
  return (
    <>
      <div class="oth-up">
        <p role="status">
          <span class="oth-label">To name a player</span>
          <strong>{teamName(auction, turn)}</strong>
        </p>
        <label class="oth-number">
          <span>Another team's turn</span>
          <select
            value={String(turn)}
            onChange={(e) => set({ ...auction, turn: Number(e.currentTarget.value) })}
          >
            {auction.setup.teams.map((team, at) => (
              <option key={at} value={String(at)} disabled={openSpots(auction, at) === 0}>
                {team}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div ref={search}>
        <Search
          takenBy={takenBy(auction)}
          players={props.players}
          onPlayer={(player) => set(name(auction, player, now()))}
        />
      </div>
      <button type="button" class="ot-btn oth-keep" onClick={() => setKeeping(true)}>
        Add a kept player
      </button>
    </>
  );
}

function Controls(
  props: AuctionRunProps & { readonly money: boolean; readonly onMoney: () => void },
): JSX.Element {
  const { auction, set, now } = props;
  const running = auction.clock.endsAt !== null || auction.clock.left !== null;
  return (
    <div class="oth-row">
      <button
        type="button"
        class="ot-btn"
        disabled={auction.sales.every((sale) => sale.kept)}
        onClick={() => set(undo(auction))}
      >
        Undo
      </button>
      {running && !auction.recess && (
        <button type="button" class="ot-btn" onClick={() => set(pause(auction, now()))}>
          {auction.clock.left === null ? "Pause" : "Go on"}
        </button>
      )}
      <Break draft={auction} now={now} set={(next) => set(next as Auction)} over={done(auction)} />
      <button
        type="button"
        class="ot-btn"
        onClick={() => window.open("?tv", "handcuff-tv", "width=1280,height=720")}
      >
        Open the TV window
      </button>
      <button type="button" class="ot-btn" aria-expanded={props.money} onClick={props.onMoney}>
        {props.money ? "Close money" : "Change money"}
      </button>
    </div>
  );
}

/** A sale opened afterwards: another team or price, or gone. */
function Change(props: AuctionRunProps & { readonly sale: Sale; readonly close: () => void }) {
  const { auction, sale, set, close } = props;
  const [team, setTeam] = useState(sale.team);
  const id = sale.player.id;
  return (
    <section class="ots-card oth-change" aria-label="Change a sale">
      <h2>{sale.player.name}</h2>
      <label class="oth-number">
        <span>Team</span>
        <select value={String(team)} onChange={(e) => setTeam(Number(e.currentTarget.value))}>
          {auction.setup.teams.map((one, at) => (
            <option key={at} value={String(at)}>
              {one}
            </option>
          ))}
        </select>
      </label>
      <Price
        label="Price ($)"
        start={String(sale.price)}
        action="Save"
        problem={(price) => changeProblem(auction, id, team, price)}
        onPrice={(price) => {
          set(change(auction, id, team, price));
          close();
        }}
      />
      <div class="oth-row">
        <button
          type="button"
          class="ot-btn"
          onClick={() => {
            set(remove(auction, id));
            close();
          }}
        >
          Undo this sale
        </button>
        <button type="button" class="ot-btn" onClick={close}>
          Close
        </button>
      </div>
    </section>
  );
}

/** A team's money, open spots and players; a tap on a player changes the sale. */
function TeamCard(
  props: AuctionRunProps & {
    readonly team: number;
    /** The box for the money the team started with, asked for by the page's button. */
    readonly money: boolean;
    readonly onSale: (sale: Sale) => void;
  },
) {
  const { auction, team, set } = props;
  const open = openSpots(auction, team);
  const title = teamName(auction, team);
  return (
    <section class="oth-team" data-now={turnOf(auction) === team && open > 0 ? "" : undefined}>
      <h2>{title}</h2>
      <p class="oth-money">
        <strong>${moneyLeft(auction, team)}</strong> left{" "}
        <span class="oth-most">
          {open === 0 ? "Full" : `max $${mostBid(auction, team)} · ${open} open`}
        </span>
      </p>
      {props.money && (
        <label class="oth-budget">
          <span>Started with ($)</span>
          <input
            type="number"
            aria-label={`Money ${title} started with`}
            value={auction.setup.money[team]}
            onChange={(e) => set(setMoney(auction, team, Number(e.currentTarget.value)))}
          />
        </label>
      )}
      <ul>
        {salesOf(auction, team).map((sale) => (
          <li key={sale.player.id}>
            <button type="button" class="oth-sale" onClick={() => props.onSale(sale)}>
              <PlayerPic
                player={{ ...sale.player, playerId: sale.player.id }}
                source="sleeper"
                size="s"
              />
              <span class="oth-sold">
                {sale.player.name}
                {sale.kept ? " (kept)" : ""}
              </span>
              <b>${sale.price}</b>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function picture(auction: Auction): void {
  const canvas = document.createElement("canvas");
  if (!drawAuction(auction, canvas)) return;
  canvas.toBlob((blob) => {
    if (blob !== null) download("auction-board.png", blob);
  });
}

function Take(props: AuctionRunProps): JSX.Element {
  const { auction, set } = props;
  const [sure, setSure] = useState(false);
  const file = (fileName: string, text: string, type: string): void =>
    download(fileName, new Blob([text], { type }));
  const button = (label: string, press: () => void): JSX.Element => (
    <button key={label} type="button" class="ot-btn" onClick={press}>
      {label}
    </button>
  );
  return (
    <div class="oth-row">
      {button("Save a file", () => file("draft.json", JSON.stringify(auction), "application/json"))}
      <OpenFile onDraft={set} />
      {button("Picture of the board", () => picture(auction))}
      {button("Spreadsheet", () => file("auction.csv", auctionCsv(auction), "text/csv"))}
      {button("Print team lists", () => window.print())}
      {button(sure ? "Yes, clear this draft" : "Start over", () =>
        sure ? set(null) : setSure(true),
      )}
      <PrintNote class="oth-printnote" />
    </div>
  );
}

/** Each team's players in lineup spots, on paper only. */
function Lists({ auction }: { readonly auction: Auction }): JSX.Element {
  return (
    <div class="oth-lists">
      {auction.setup.teams.map((title, team) => (
        <section key={team}>
          <h2>{title}</h2>
          <ul>
            {seated(auction.setup.lineup, salesOf(auction, team)).map((seat, at) => (
              <li key={at}>
                <b>{seat.spot}</b>{" "}
                {seat.entry === null ? "" : `${seat.entry.player.name}, $${seat.entry.price}`}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

export function AuctionRun(props: AuctionRunProps): JSX.Element {
  const { auction } = props;
  const [changing, setChanging] = useState<string | null>(null);
  const [money, setMoneyOpen] = useState(false);
  const sale = changing === null ? null : soldTo(auction, changing);
  const over = done(auction);
  return (
    <>
      <style>{AUCTION_CSS}</style>
      <div class="oth-run">
        {sale !== null && (
          <Change key={sale.player.id} {...props} sale={sale} close={() => setChanging(null)} />
        )}
        {over && <p class="oth-up">The auction is done.</p>}
        {!over && auction.block === null && sale === null && <Naming {...props} />}
        {auction.block !== null && sale === null && <OnBlock {...props} />}
        <Controls {...props} money={money} onMoney={() => setMoneyOpen(!money)} />
        {over && <Take {...props} />}
        <div class="oth-teams">
          {auction.setup.teams.map((_, team) => (
            <TeamCard
              key={team}
              {...props}
              team={team}
              money={money}
              onSale={(s) => setChanging(s.player.id)}
            />
          ))}
        </div>
        {!over && <Take {...props} />}
      </div>
      <Lists auction={auction} />
    </>
  );
}
