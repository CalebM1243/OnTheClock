/** My plan before an auction (#3002): each roster spot's dollars, and up to four players for
 * it, first choice first. The person's own, to keep count: nothing here is advice. */
import type { JSX } from "preact";
import { useContext, useMemo, useRef } from "preact/hooks";

import {
  bump,
  examples,
  fits,
  spotsIn,
  startPlan,
  stepOf,
  STARTS,
  type Priced,
  type Spot,
} from "../../cheatsheet/money-plan";
import type { BoardPlayer, PlanPlayer } from "../../core/api.gen";
import { bareId } from "../../core/player-id";
import { sheetSettings, type LeagueSetup } from "../../site/league-setup";
import type { TextStore } from "../../dashboard/remembered";
import type { Price, Prices } from "../prices";
import { AuctionContext, KeptContext } from "../views";
import { Choices, Open, useFocusIn, type Offered } from "./Choices";
import type { PlanServer } from "./load";
import { CHOICES, leagueKey, LIKELY, planned } from "./model";
import {
  alsoOn,
  firstsOver,
  goneSpots,
  leftOver,
  madePlan,
  playersOn,
  toSave,
  withPlayers,
  type Input,
  type Made,
} from "./money";
import { useMoney, type MoneyState } from "./use-money";
import type { MoneyPlan } from "./use-plan";

export const MONEY_CSS = `
.otbp-starts { display: flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-2); margin: 0 0 var(--ot-space-3); }
.otbp-steps { display: flex; align-items: center; gap: var(--ot-space-2); margin-left: auto; }
.otbp-steps strong { min-width: 2.5em; text-align: center; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; font-variant-numeric: tabular-nums; }
.otbp-steps button:disabled { opacity: 0.45; cursor: default; }
.otbp-gone { margin-bottom: var(--ot-space-3); }
`;

export interface MoneyViewProps {
  readonly players: readonly BoardPlayer[];
  /** Who is on My list. */
  readonly list: readonly BoardPlayer[];
  readonly setup: LeagueSetup;
  readonly server: PlanServer;
  readonly storage: TextStore;
}

const NO_PRICES: Pick<Prices, "priced"> = { priced: [] };

export function MoneyView(props: MoneyViewProps): JSX.Element {
  const { setup, server, storage } = props;
  const state = useMoney(server, leagueKey(setup.source), storage);
  const auction = useContext(AuctionContext);
  const settled = auction === null || auction.prices !== null || auction.failed;
  if (setup.rookie !== undefined)
    return (
      <p>
        This plan is for a whole roster, and your draft is for rookies only.{" "}
        <a href="/app/cheatsheet/">See the price list.</a>
      </p>
    );
  return (
    <>
      <p>
        Your own plan: dollars and up to {CHOICES} players for each roster spot, first choice first.
        A way to keep count, not advice.
      </p>
      <p role="status" class="otd-problem">
        {state.said}
      </p>
      {state.ready && settled ? (
        <Spots {...props} state={state} prices={auction?.prices ?? null} />
      ) : (
        state.said === "" && <p role="status">Reading your plan…</p>
      )}
    </>
  );
}

interface SpotsProps extends MoneyViewProps {
  readonly state: MoneyState;
  readonly prices: Prices | null;
}

function Spots(props: SpotsProps): JSX.Element {
  const { setup, state, prices } = props;
  const { saved } = state;
  const at = useMemo((): Input => {
    const settings = sheetSettings(setup);
    const slots = settings.slots ?? setup.slots;
    const rounds = Object.values(setup.slots).reduce((sum, n) => sum + (n ?? 0), 0);
    return {
      spots: spotsIn(slots, rounds),
      money: prices?.budget ?? settings.budget ?? setup.budget,
      bought: [],
      players: (prices ?? NO_PRICES).priced,
    };
  }, [setup, prices]);
  const made = useMemo(() => madePlan(saved, at), [saved, at]);
  if (made === null) return <p>There is not a dollar for every roster spot, so nothing to plan.</p>;
  const set = (dollars: Made["dollars"]): void => void state.save(toSave(saved, at, made, dollars));
  return (
    <>
      <Head {...props} at={at} made={made} onStart={set} />
      <Gone saved={saved} at={at} onSave={(next) => void state.save(next)} />
      <SpotList {...props} at={at} made={made} onDollars={set} />
    </>
  );
}

interface InnerProps extends SpotsProps {
  readonly at: Input;
  readonly made: Made;
}

/** The three starts and where the money stands. */
function Head(
  props: InnerProps & { readonly onStart: (dollars: Made["dollars"]) => void },
): JSX.Element {
  const { at, made, prices, setup } = props;
  const left = leftOver(made, at.money);
  const { cost, over } = firstsOver(props.state.saved, made.open, at.money, priceIn(prices));
  return (
    <>
      <div class="otbp-starts" role="group" aria-label="Start the plan from">
        <span>Start from:</span>
        {STARTS.map(({ start, name }) => (
          <button
            key={start}
            type="button"
            class="ot-btn"
            onClick={() => {
              const next = startPlan(at.spots, at.money, at.players, start);
              if (next !== null) props.onStart(next);
            }}
          >
            {name}
          </button>
        ))}
      </div>
      <p class="otbp-sum" role="status">
        ${at.money} to spend. {left > 0 ? `$${left} left over.` : "All of it is planned."}
        {setup.defenders > 0 && ` $${setup.defenders} more is kept for defenders, $1 each.`}
      </p>
      {useContext(KeptContext).size > 0 && (
        <p>Keeping a player? Give his spot what he costs you, and put him on it.</p>
      )}
      {over > 0 && (
        <p class="otbp-over">
          Your first choices usually go for ${cost} together. With $1 for each other spot, that is $
          {over} more than you have.
        </p>
      )}
    </>
  );
}

const priceIn =
  (prices: Prices | null) =>
  (id: string): number =>
    Math.max(1, prices?.by.get(bareId(id))?.price ?? 1);

/** Players of a spot the lineup no longer has: listed until they are taken off. */
function Gone(props: {
  readonly saved: MoneyPlan | null;
  readonly at: Input;
  readonly onSave: (plan: MoneyPlan) => void;
}): JSX.Element | null {
  const card = useRef<HTMLLIElement>(null);
  const focus = useFocusIn(card);
  const gone = goneSpots(props.saved, props.at.spots);
  if (gone.length === 0) return null;
  return (
    <ul class="otbp-rounds otbp-gone">
      <li class="otbp-round" ref={card} tabIndex={-1} aria-label="No spot for">
        <h3>No spot for</h3>
        <p>Your lineup changed. Add them to another spot, or take them off.</p>
        {gone.map((spot) => (
          <Choices
            key={spot.id}
            players={spot.players ?? []}
            onSet={(players) => props.onSave(withPlayers(props.saved, spot.id, players))}
            focus={focus}
            notesOf={() => []}
          />
        ))}
      </li>
    </ul>
  );
}

/** Whom to offer for a spot: from My list who fits its dollars, then who costs about that. */
function offersFor(
  spot: Spot,
  dollars: number,
  list: readonly BoardPlayer[],
  named: readonly Priced[],
  byId: ReadonlyMap<string, BoardPlayer>,
  price: (id: string) => number,
): readonly Offered[] {
  const mine = list
    .filter((p) => fits(spot.slot, p.position as Priced["position"]))
    .filter((p) => price(p.playerId) <= dollars)
    .sort((a, b) => price(b.playerId) - price(a.playerId))
    .slice(0, LIKELY - 2);
  const held = new Set(mine.map((p) => p.playerId));
  const others = named.flatMap((p) => byId.get(bareId(p.id)) ?? []);
  const offer = (listed: boolean) => (player: BoardPlayer) => ({
    player,
    listed,
    price: `$${price(player.playerId)}`,
  });
  return [
    ...mine.map(offer(true)),
    ...others.filter((p) => !held.has(p.playerId)).map(offer(false)),
  ];
}

function SpotList(
  props: InnerProps & { readonly onDollars: (dollars: Made["dollars"]) => void },
): JSX.Element {
  const { players, list, state, prices, at, made } = props;
  const { saved } = state;
  const kept = useContext(KeptContext);
  const price = priceIn(prices);
  const byId = useMemo(() => new Map(players.map((p) => [bareId(p.playerId), p])), [players]);
  // Nobody already planned, and nobody a team has kept, is offered.
  const taken = new Set([
    ...(saved?.spots ?? []).flatMap((s) => (s.players ?? []).map((p) => bareId(p.playerId))),
    ...[...kept].map(bareId),
  ]);
  const free = (id: string): boolean => !taken.has(bareId(id));
  const named = examples(
    at.spots,
    made.dollars,
    at.players.filter((p) => free(p.id)),
  );
  const mine = prices === null ? [] : list.filter((p) => free(p.playerId));
  const left = leftOver(made, at.money);
  const press = (id: string, direction: 1 | -1): void =>
    props.onDollars(bump(made.open, made.dollars, at.money, id, direction));
  return (
    <ol class="otbp-rounds">
      {made.open.map((spot) => {
        const dollars = made.dollars[spot.id] ?? 1;
        const fitting = players.filter((p) => fits(spot.slot, p.position as Priced["position"]));
        return (
          <SpotCard
            key={spot.id}
            spot={spot}
            dollars={dollars}
            step={stepOf(at.money)}
            canAdd={left > 0}
            onPress={(direction) => press(spot.id, direction)}
            chosen={playersOn(saved, spot.id)}
            onSet={(next) => void state.save(withPlayers(saved, spot.id, next))}
            offers={offersFor(spot, dollars, mine, named.get(spot.id) ?? [], byId, price)}
            players={fitting}
            priceOf={(id) => prices?.by.get(bareId(id))}
            alsoOf={(id) => alsoOn(saved, at.spots, spot.id, id)}
          />
        );
      })}
    </ol>
  );
}

interface SpotCardProps {
  readonly spot: Spot;
  readonly dollars: number;
  readonly step: number;
  readonly canAdd: boolean;
  readonly onPress: (direction: 1 | -1) => void;
  readonly chosen: readonly PlanPlayer[];
  readonly onSet: (players: readonly PlanPlayer[]) => void;
  readonly offers: readonly Offered[];
  /** Everyone who may play there. */
  readonly players: readonly BoardPlayer[];
  readonly priceOf: (playerId: string) => Price | undefined;
  readonly alsoOf: (playerId: string) => readonly string[];
}

/** His likely price and the most worth bidding, as on the cheat sheet; and his other spots. */
function notesOf(props: SpotCardProps, id: string): readonly (JSX.Element | false)[] {
  const price = props.priceOf(id);
  const also = props.alsoOf(id);
  return [
    price !== undefined && <span>about ${price.price}</span>,
    price !== undefined && price.bidUpTo > price.price && <span>bid to ${price.bidUpTo}</span>,
    also.length > 0 && <span>also {also.join(", ")}</span>,
  ];
}

function SpotCard(props: SpotCardProps): JSX.Element {
  const { spot, dollars, step, chosen, onSet } = props;
  const card = useRef<HTMLLIElement>(null);
  const focus = useFocusIn(card);
  const { label } = spot;
  return (
    <li class="otbp-round" ref={card} tabIndex={-1} aria-label={`${label}, $${dollars}`}>
      <h3>
        {label}
        <span class="otbp-steps">
          <button
            type="button"
            class="otbp-icon"
            aria-label={`Take $${step} from ${label}`}
            disabled={dollars <= 1}
            onClick={() => props.onPress(-1)}
          >
            −
          </button>
          <strong>${dollars}</strong>
          <button
            type="button"
            class="otbp-icon"
            aria-label={`Add $${step} to ${label}`}
            disabled={!props.canAdd}
            onClick={() => props.onPress(1)}
          >
            +
          </button>
        </span>
      </h3>
      {chosen.length > 0 && (
        <Choices
          players={chosen}
          onSet={onSet}
          focus={focus}
          notesOf={(player) => notesOf(props, player.playerId)}
        />
      )}
      {chosen.length < CHOICES && (
        <Open
          likely={chosen.length === 0 ? props.offers : []}
          chips={`About $${dollars} for ${label}`}
          players={props.players}
          held={chosen}
          title={label}
          onAdd={(player) => {
            onSet([...chosen, planned(player)]);
            focus(".otbp-chip, .otbp-more");
          }}
        />
      )}
    </li>
  );
}
