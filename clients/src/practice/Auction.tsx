/** A practice auction's own part, under the panel: the bid, and, for when the panel can't
 * say them, the money, the last sale and who is up. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AuctionOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import type { Session } from "./session";
import { Position } from "./Position";
import { dollars, placeBid, type Client, type PracticeState } from "./load";

function Money({ auction }: { readonly auction: AuctionOut }): JSX.Element {
  return (
    <p class="otp-money">
      <strong>${auction.budgetLeft}</strong> of ${auction.budget} left · {auction.spotsLeft}{" "}
      {auction.spotsLeft === 1 ? "spot" : "spots"} to fill · most you can bid{" "}
      <strong>${auction.maxBid}</strong>
    </p>
  );
}

function LastSale({ auction }: { readonly auction: AuctionOut }): JSX.Element | null {
  const sale = auction.lastSale;
  if (sale === null) return null;
  const yours =
    sale.yourBid === null ? "" : sale.yourBid === 0 ? " You passed." : ` You bid $${sale.yourBid}.`;
  return (
    <p class="otp-note" aria-live="polite">
      Last sale: {sale.name} to {sale.team} for ${sale.price}.{yours}
    </p>
  );
}

/** Above the players left when it is the person's turn to put one up. */
export function PutUpFirst(props: {
  readonly most: string;
  readonly maxBid: number;
  readonly onMost: (most: string) => void;
}): JSX.Element {
  return (
    <div class="otp-putup">
      <p role="status">
        <strong>Your turn to put a player up.</strong> Say the most you'll pay, then choose him
        below. You open the bidding at $1.
      </p>
      <MostField value={props.most} most={props.maxBid} onInput={props.onMost} />
    </div>
  );
}

/** The most-to-pay field, shared by putting a player up and bidding. */
export function MostField(props: {
  readonly value: string;
  readonly most: number;
  readonly onInput: (value: string) => void;
}): JSX.Element {
  return (
    <label class="otp-most">
      The most you'll pay
      <input
        value={props.value}
        inputMode="numeric"
        placeholder={`$1 to $${props.most}`}
        autocomplete="off"
        onInput={(e) => props.onInput(e.currentTarget.value)}
      />
    </label>
  );
}

/** Who is up for bids, and who put him up. */
function UpFor(props: { readonly block: NonNullable<AuctionOut["block"]> }): JSX.Element {
  const { block } = props;
  return (
    <div class="otp-up ot-taps">
      <Tap
        player={{
          playerId: block.playerId,
          name: block.name,
          position: block.position,
          team: block.nflTeam,
          facts: {
            tiles: block.nominator === null ? [] : [{ name: "Put up by", value: block.nominator }],
          },
        }}
        size="m"
      />
      <p>
        <span class="otp-up-label">Up for bids:</span>{" "}
        <strong class="otp-up-name">{block.name}</strong>{" "}
        <span>
          <Position position={block.position} />
          {block.nflTeam === null ? "" : ` ${block.nflTeam}`}, put up by{" "}
          {block.nominator ?? "a team"}
        </span>
      </p>
    </div>
  );
}

function BidBox(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly auction: AuctionOut;
  readonly onChange: (draft: PracticeState) => void;
  /** The most the panel says to bid on him: an empty box bids it. Null: no answer yet;
   * 0: let him go. */
  readonly advised: number | null;
  /** The draft is being finished for the person: the buttons wait. */
  readonly waiting: boolean;
  /** The server turned the bid away with this status as the draft's end (a 404). */
  readonly onGone?: (status: number) => void;
}): JSX.Element | null {
  const { auction } = props;
  const [text, setText] = useState("");
  const [sending, setBusy] = useState(false);
  const busy = sending || props.waiting;
  const [problem, setProblem] = useState<string | null>(null);
  // A message from before a new key no longer holds.
  useEffect(() => setProblem(null), [props.api]);
  const block = auction.block;
  if (block === null) return null;
  const shown = text.trim() === "" && props.advised ? props.advised : null;
  const amount = shown ?? dollars(text, auction.maxBid);
  // The buttons stay on while a bid is sent (a second press does nothing), so the keyboard
  // keeps its place for the next player up.
  const send = async (most: number | null): Promise<void> => {
    if (busy) return;
    if (most === null) {
      setProblem(`Type a whole number of dollars, at most $${auction.maxBid}, or pass.`);
      return;
    }
    setBusy(true);
    setProblem(null);
    const answer = await placeBid(props.api, props.draft.draftId, most);
    setBusy(false);
    setText("");
    if (answer.ok) props.onChange(answer.value);
    else if (answer.status === 404 && props.onGone !== undefined) props.onGone(answer.status);
    else setProblem(answer.message);
  };
  return (
    <form
      class="otp-block"
      aria-label="Up for bids"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        // "0" is the Pass button's word: typed in the box it is a slip, so it is told like
        // any other number that can't be a bid.
        void send(amount === 0 ? null : amount);
      }}
    >
      <UpFor block={block} />
      <div class="otp-bid">
        <MostField value={text} most={auction.maxBid} onInput={setText} />
        {/* The amber button is what the panel advises: with "Let go" and nothing typed, Pass. */}
        <div class="otp-actions" data-pass={props.advised === 0 && text.trim() === ""}>
          <button type="submit" aria-disabled={sending} disabled={props.waiting} data-busy={busy}>
            {/* A ceiling, not a bid: he goes for $1 over the next team's most. */}
            {amount ? `Bid up to $${amount}` : "Bid"}
          </button>
          <button
            type="button"
            class="otp-secondary"
            aria-disabled={sending}
            disabled={props.waiting}
            onClick={() => void send(0)}
          >
            Pass
          </button>
        </div>
      </div>
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
    </form>
  );
}

export function AuctionBox(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly auction: AuctionOut;
  readonly onChange: (draft: PracticeState) => void;
  readonly advised: number | null;
  readonly waiting: boolean;
  readonly onGone?: (status: number) => void;
}): JSX.Element {
  const { auction } = props;
  return (
    <section class="otp-auction" aria-label="Auction">
      <Money auction={auction} />
      <LastSale auction={auction} />
      {auction.phase === "bid" ? (
        <BidBox
          key={auction.block?.playerId ?? ""}
          api={props.api}
          draft={props.draft}
          auction={auction}
          onChange={props.onChange}
          advised={props.advised}
          waiting={props.waiting}
          {...(props.onGone === undefined ? {} : { onGone: props.onGone })}
        />
      ) : null}
    </section>
  );
}

/** An auction's bids, under the advice they follow. */
export function Bidding(props: {
  readonly api: Client;
  readonly draft: PracticeState;
  readonly session: Session;
  readonly onChange: (draft: PracticeState) => void;
  readonly onGone: (status: number) => void;
}): JSX.Element | null {
  const { draft } = props;
  const { auto, told } = props.session;
  if (draft.auction === null || draft.complete) return null;
  return (
    <AuctionBox
      api={props.api}
      draft={draft}
      auction={draft.auction}
      onChange={props.onChange}
      advised={auto.on ? null : told.bid}
      waiting={auto.on}
      onGone={props.onGone}
    />
  );
}
