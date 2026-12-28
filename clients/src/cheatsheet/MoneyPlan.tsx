/**
 * "Your money" on an auction's cheat sheet (#2119): dollars for every spot, a player or two
 * who go for about that, minus and plus, and what is left over. Kept on this phone for each
 * league, and printed with the sheet.
 */
import { Fragment, type JSX } from "preact";
import { useState } from "preact/hooks";

import type { DraftContext } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { PlayerOpener, TapName } from "../player/Tap";
import {
  bump,
  examples,
  fitPlan,
  planned,
  pricedOf,
  seatBought,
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
import type { Row } from "./sheet";

export const MONEY_PLAN_KEY = "ontheclock.moneyplan.v1";

interface Saved {
  readonly dollars: Dollars;
  readonly money: number;
}

function readAll(storage: TextStore | undefined): Record<string, unknown> {
  try {
    const value: unknown = JSON.parse(storage?.getItem(MONEY_PLAN_KEY) || "{}");
    return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

/** The plan kept for this league, or null when there is none that can be read. */
export function loadPlan(storage: TextStore | undefined, key: string): Saved | null {
  const found = readAll(storage)[key] as Partial<Saved> | null | undefined;
  if (typeof found?.money !== "number" || typeof found.dollars !== "object") return null;
  const dollars = Object.entries(found.dollars ?? {}).filter(
    (e): e is [string, number] => typeof e[1] === "number" && Number.isFinite(e[1]),
  );
  return { money: found.money, dollars: Object.fromEntries(dollars) };
}

function savePlan(storage: TextStore | undefined, key: string, plan: Saved): void {
  try {
    storage?.setItem(MONEY_PLAN_KEY, JSON.stringify({ ...readAll(storage), [key]: plan }));
  } catch {
    // Blocked or full storage: the plan lasts as long as the page.
  }
}

export interface PlanInput {
  readonly context: DraftContext;
  readonly rows: readonly Row[];
  /** What the person still has to spend, without what is kept for defenders. */
  readonly money: number;
  readonly bought: readonly Bought[];
  /** Spots for defenders, $1 each, already off `money`. */
  readonly defenders: number;
  readonly planKey: string;
  readonly storage?: TextStore | undefined;
}

export interface PlanLine {
  readonly spot: Spot;
  readonly dollars: number;
  /** Who goes for about that; for a spot already filled, the player on it. */
  readonly players: readonly Priced[];
  readonly yours?: Bought;
}

export interface Plan {
  readonly lines: readonly PlanLine[];
  /** Everything there is to spend or was spent: what the plan adds up to at most. */
  readonly budget: number;
  readonly left: number;
  readonly step: number;
  readonly defenders: number;
  readonly press: (id: string, direction: 1 | -1) => void;
  readonly begin: (start: Start) => void;
}

/** The plan for this sheet, or null when there is no money to plan with. */
export function useMoneyPlan(input: PlanInput | null): Plan | null {
  const [changed, setChanged] = useState<{ key: string; plan: Saved } | null>(null);
  if (input === null) return null;
  const { money, planKey, storage, defenders } = input;
  const players = pricedOf(input.rows);
  const spots = spotsOf(input.context);
  const { held, open } = seatBought(spots, input.bought);
  const saved = changed?.key === planKey ? changed.plan : loadPlan(storage, planKey);
  const dollars =
    saved === null ? startPlan(open, money, players, "even") : fitPlan(open, saved, money);
  if (dollars === null || open.length === 0) return null;
  const keep = (next: Dollars): void => {
    const plan = { money, dollars: next };
    savePlan(storage, planKey, plan);
    setChanged({ key: planKey, plan });
  };
  const named = examples(open, dollars, players);
  const paid = input.bought.reduce((n, p) => n + p.paid, 0);
  return {
    lines: spots.map((spot) => {
      const mine = held.get(spot.id);
      return mine === undefined
        ? { spot, dollars: dollars[spot.id] ?? 1, players: named.get(spot.id) ?? [] }
        : { spot, dollars: mine.paid, players: [], yours: mine };
    }),
    budget: money + paid + defenders,
    left: money - planned(open, dollars),
    step: stepOf(money),
    defenders,
    press: (id, direction) => keep(bump(open, dollars, money, id, direction)),
    begin: (start) => {
      const next = startPlan(open, money, players, start);
      if (next !== null) keep(next);
    },
  };
}

/** "about $34: Player A, Player B", or who is on a spot already filled. */
export function whoWords(line: PlanLine): string {
  if (line.yours !== undefined) return `yours: ${line.yours.name}`;
  const first = line.players[0];
  if (first === undefined) return "";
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
        yours: <TapName player={{ ...yours, playerId: yours.id }} />
      </>
    );
  }
  const first = players[0];
  if (first === undefined) return null;
  return (
    <>
      about ${first.price}:{" "}
      {players.map((p, i) => (
        <Fragment key={p.id}>
          {i > 0 && ", "}
          <TapName
            player={{
              playerId: p.id,
              name: p.name,
              position: p.position,
              team: p.team,
              facts: { tiles: [{ name: "Likely price", value: `$${p.price}` }] },
            }}
          />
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
            disabled={line.dollars <= 1}
            onClick={() => plan.press(id, -1)}
          >
            −
          </button>
          <button
            type="button"
            aria-label={`Add $${plan.step} to ${label}`}
            disabled={plan.left <= 0}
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
    <PlayerOpener platform="sleeper">
      <section class="cs-money" id="cs-money" aria-labelledby="cs-money-title">
        <h3 id="cs-money-title">Your money: ${plan.budget}</h3>
        <p class="cs-foot">
          A way to keep count, not advice. The prices are the likely ones{dayOf(props.readAt)}, with
          the whole league's money to spend. Late in a draft the names can be off.
        </p>
        <div class="cs-money-starts cs-noprint" role="group" aria-label="Start the plan from">
          <span>Start from:</span>
          {STARTS.map(({ start, name }) => (
            <button key={start} type="button" onClick={() => plan.begin(start)}>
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
        <p role="status">
          {leftWords(plan)}
          {plan.left <= 0 && (
            <span class="cs-noprint"> To add to a spot, take from another one first.</span>
          )}
        </p>
      </section>
    </PlayerOpener>
  );
}
