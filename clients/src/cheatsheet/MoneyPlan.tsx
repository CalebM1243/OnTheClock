/**
 * "Your money" on an auction's cheat sheet (#2119): dollars for every spot, a player or two
 * who go for about that (or the person's own for the spot), minus and plus, and what is left
 * over. It is My plan on the Board, saved on the account, and printed with the sheet.
 */
import { Fragment, type JSX } from "preact";
import { useState } from "preact/hooks";

import type { DraftContext } from "../core/api.gen";
import { bareId } from "../core/player-id";
import { TapName } from "../player/Tap";
import { leftOver, madePlan, paidFor, playersOn, toSave, type Input } from "../board/plan/money";
import type { MoneyPlan as Kept } from "../board/plan/use-plan";
import {
  bump,
  examples,
  pricedOf,
  spotsOf,
  startPlan,
  stepOf,
  STARTS,
  type Bought,
  type Dollars,
  type Priced,
  type Spot,
  type Start,
} from "./money-plan";
import { useSheetMoney } from "./PlanBlock";
import type { Row } from "./sheet";

export interface PlanInput {
  readonly context: DraftContext;
  readonly rows: readonly Row[];
  /** What the person still has to spend, without what is kept for defenders. */
  readonly money: number;
  readonly bought: readonly Bought[];
  /** Spots for defenders, $1 each, already off `money`. */
  readonly defenders: number;
}

export interface PlanLine {
  readonly spot: Spot;
  readonly dollars: number;
  /** Who goes for about that; for a spot already filled, the player on it. */
  readonly players: readonly Priced[];
  /** `players` are the person's own for this spot, first choice first. */
  readonly chosen: boolean;
  readonly yours?: Bought;
}

export interface Plan {
  readonly lines: readonly PlanLine[];
  /** Everything there is to spend or was spent: what the plan adds up to at most. */
  readonly budget: number;
  readonly left: number;
  readonly step: number;
  readonly defenders: number;
  /** The account's plan is read, so it may be changed. */
  readonly ready: boolean;
  /** What the person should know of the last read or save. */
  readonly said: string;
  readonly press: (id: string, direction: 1 | -1) => void;
  readonly begin: (start: Start) => void;
}

/** The person's own players for a spot, priced as on this sheet; one it doesn't list, $1. */
function chosenFor(saved: Kept | null, id: string, rows: readonly Row[]): readonly Priced[] {
  return playersOn(saved, id).map((player) => {
    const row = rows.find((r) => bareId(r.id) === bareId(player.playerId));
    return {
      id: player.playerId,
      name: player.name,
      position: (player.position ?? null) as Priced["position"],
      team: player.team ?? null,
      price: Math.max(1, row?.price ?? 1),
      value: row?.value ?? 0,
    };
  });
}

/** The plan for this sheet, or null when there is no money to plan with. */
export function useMoneyPlan(input: PlanInput | null): Plan | null {
  const account = useSheetMoney();
  // Without an account to save it on, a change lasts as long as the page.
  const [own, setOwn] = useState<Kept | null>(null);
  if (input === null) return null;
  const { money, bought, defenders } = input;
  const at: Input = {
    spots: spotsOf(input.context),
    money,
    bought,
    players: pricedOf(input.rows),
  };
  const saved = account === null ? own : account.saved;
  const made = madePlan(saved, at);
  if (made === null) return null;
  const { held, open, dollars } = made;
  const keep = (next: Dollars): void => {
    const plan = toSave(saved, at, made, next);
    if (account === null) setOwn(plan);
    else void account.save(plan);
  };
  const chosen = new Map(open.map((s) => [s.id, chosenFor(saved, s.id, input.rows)]));
  const mine = new Set([...chosen.values()].flat().map((p) => bareId(p.id)));
  const named = examples(
    open.filter((s) => chosen.get(s.id)?.length === 0),
    dollars,
    at.players.filter((p) => !mine.has(bareId(p.id))),
  );
  return {
    lines: at.spots.map((spot): PlanLine => {
      const yours = held.get(spot.id);
      if (yours !== undefined)
        return { spot, dollars: yours.paid, players: [], chosen: false, yours };
      const wanted = chosen.get(spot.id) ?? [];
      const players = wanted.length > 0 ? wanted : (named.get(spot.id) ?? []);
      return { spot, dollars: dollars[spot.id] ?? 1, players, chosen: wanted.length > 0 };
    }),
    budget: money + paidFor(bought) + defenders,
    left: leftOver(made, money),
    step: stepOf(money),
    defenders,
    ready: account?.ready ?? true,
    said: account?.said ?? "",
    press: (id, direction) => keep(bump(open, dollars, money, id, direction)),
    begin: (start) => {
      const next = startPlan(open, money, at.players, start);
      if (next !== null) keep(next);
    },
  };
}

/** "about $34: Player A, Player B", the person's own as "your plan: Player A $34, Player B
 * $29", or who is on a spot already filled. */
export function whoWords(line: PlanLine): string {
  if (line.yours !== undefined) return `yours: ${line.yours.name}`;
  const first = line.players[0];
  if (first === undefined) return "";
  if (line.chosen)
    return `your plan: ${line.players.map((p) => `${p.name} $${p.price}`).join(", ")}`;
  return `about $${first.price}: ${line.players.map((p) => p.name).join(", ")}`;
}

const leftWords = (plan: Plan): string =>
  plan.left > 0 ? `$${plan.left} left over.` : "All of it is planned.";

/** The plan as lines of words, for the page kept on the phone. */
export function planWords(plan: Plan): readonly string[] {
  return [
    ...plan.lines.map((line) => {
      const who = whoWords(line);
      return `${line.spot.label}: $${line.dollars}${who === "" ? "" : ` (${who})`}`;
    }),
    ...(plan.defenders > 0 ? [`Defenders: $${plan.defenders}`] : []),
    leftWords(plan),
  ];
}

/** The same words as `whoWords`, with each name opening the player's view. */
function Who({ line }: { readonly line: PlanLine }): JSX.Element | null {
  const { yours, players } = line;
  if (yours !== undefined) {
    return (
      <>
        yours: <TapName player={{ ...yours, playerId: bareId(yours.id) }} />
      </>
    );
  }
  const first = players[0];
  if (first === undefined) return null;
  return (
    <>
      {line.chosen ? "your plan" : `about $${first.price}`}:{" "}
      {players.map((p, i) => (
        <Fragment key={p.id}>
          {i > 0 && ", "}
          <TapName
            player={{
              playerId: bareId(p.id),
              name: p.name,
              position: p.position,
              team: p.team,
              facts: { tiles: [{ name: "Likely price", value: `$${p.price}` }] },
            }}
          />
          {line.chosen && ` $${p.price}`}
        </Fragment>
      ))}
    </>
  );
}

function Line(props: { readonly line: PlanLine; readonly plan: Plan }): JSX.Element {
  const { line, plan } = props;
  const { id, label } = line.spot;
  return (
    <li>
      <b>{label}</b> <strong>${line.dollars}</strong>{" "}
      <small>
        <Who line={line} />
      </small>
      {line.yours === undefined && (
        <span class="cs-money-steps cs-noprint">
          <button
            type="button"
            aria-label={`Take $${plan.step} from ${label}`}
            disabled={!plan.ready || line.dollars <= 1}
            onClick={() => plan.press(id, -1)}
          >
            −
          </button>
          <button
            type="button"
            aria-label={`Add $${plan.step} to ${label}`}
            disabled={!plan.ready || plan.left <= 0}
            onClick={() => plan.press(id, 1)}
          >
            +
          </button>
        </span>
      )}
    </li>
  );
}

/** The day the prices are from, or nothing when that isn't known. */
function dayOf(readAt: string | null | undefined): string {
  const when = readAt === null || readAt === undefined ? NaN : Date.parse(readAt);
  if (Number.isNaN(when)) return "";
  const day = new Date(when).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  return ` of ${day}`;
}

export function MoneyPlan(props: {
  readonly plan: Plan;
  readonly readAt: string | null | undefined;
}): JSX.Element {
  const { plan } = props;
  return (
    <section class="cs-money" id="cs-money" aria-labelledby="cs-money-title">
      <h3 id="cs-money-title">Your money: ${plan.budget}</h3>
      <p class="cs-foot">
        A way to keep count, not advice. The prices are the likely ones{dayOf(props.readAt)}, with
        the whole league's money to spend. Late in a draft the names can be off.
      </p>
      <div class="cs-money-starts cs-noprint" role="group" aria-label="Start the plan from">
        <span>Start from:</span>
        {STARTS.map(({ start, name }) => (
          <button
            key={start}
            type="button"
            disabled={!plan.ready}
            onClick={() => plan.begin(start)}
          >
            {name}
          </button>
        ))}
      </div>
      <ul>
        {plan.lines.map((line) => (
          <Line key={line.spot.id} line={line} plan={plan} />
        ))}
        {plan.defenders > 0 && (
          <li>
            <b>Defenders</b> <strong>${plan.defenders}</strong> <small>$1 each</small>
          </li>
        )}
      </ul>
      <a class="ot-btn cs-noprint" href="/app/board/#my-plan">
        Choose players in My plan
      </a>
      {plan.said !== "" && (
        <p role="alert" class="cs-noprint">
          {plan.said}
        </p>
      )}
      <p role="status">
        {leftWords(plan)}
        {plan.left <= 0 && (
          <span class="cs-noprint"> To add to a spot, take from another one first.</span>
        )}
      </p>
    </section>
  );
}
