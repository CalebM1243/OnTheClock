/** Before the draft: the teams in their order, the rounds, the lineup and the clock. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { drawnNote, FillIn, useDrawn } from "./FillIn";

import {
  DEFAULT_BID_SECONDS,
  DEFAULT_MIN_BID,
  DEFAULT_MONEY,
  MAX_MONEY,
  newAuction,
} from "./auction-model";
import type { LeagueRules } from "./from-elsewhere";
import type { Held } from "./keep";
import {
  DEFAULT_LINEUP,
  MAX_ROUNDS,
  MAX_TEAMS,
  MIN_TEAMS,
  newDraft,
  type Setup,
  type Spot,
  SPOTS,
  spotsOf,
} from "./model";
import { OpenFile } from "./OpenFile";

const CLOCKS: readonly (readonly [number, string])[] = [
  [0, "No clock"],
  [60, "1 minute"],
  [90, "1 minute 30"],
  [120, "2 minutes"],
  [180, "3 minutes"],
  [300, "5 minutes"],
];

const BID_CLOCKS: readonly (readonly [number, string])[] = [
  [0, "No clock"],
  [5, "5 seconds"],
  [10, "10 seconds"],
  [15, "15 seconds"],
  [20, "20 seconds"],
  [30, "30 seconds"],
];

interface Form {
  readonly auction: boolean;
  readonly money: number;
  readonly minBid: number;
  readonly bidSeconds: number;
  /** One name a line, first pick first. */
  readonly names: string;
  readonly rounds: number;
  readonly snake: boolean;
  readonly lineup: Setup["lineup"];
  readonly seconds: number;
}

const FRESH: Form = {
  auction: false,
  money: DEFAULT_MONEY,
  minBid: DEFAULT_MIN_BID,
  bidSeconds: DEFAULT_BID_SECONDS,
  names: Array.from({ length: 12 }, (_, at) => `Team ${at + 1}`).join("\n"),
  rounds: spotsOf(DEFAULT_LINEUP),
  snake: true,
  lineup: DEFAULT_LINEUP,
  seconds: 90,
};

export const teamsIn = (names: string): string[] =>
  names
    .split("\n")
    .map((name) => name.trim())
    .filter((name) => name !== "");

/** What stands in the way of starting, in words; null when nothing does. */
export function problemWith(names: string): string | null {
  const count = teamsIn(names).length;
  if (count < MIN_TEAMS) return `Name at least ${MIN_TEAMS} teams.`;
  return count > MAX_TEAMS ? `At most ${MAX_TEAMS} teams.` : null;
}

function Count(props: {
  readonly label: string;
  readonly value: number;
  readonly most: number;
  readonly onValue: (value: number) => void;
}): JSX.Element {
  return (
    <label class="oth-number">
      <span>{props.label}</span>
      <input
        type="number"
        min={0}
        max={props.most}
        value={props.value}
        onChange={(event) => {
          const value = Math.floor(Number(event.currentTarget.value));
          props.onValue(Math.min(props.most, Math.max(0, value || 0)));
        }}
      />
    </label>
  );
}

type Change = (change: Partial<Form>) => void;

function Choice<T extends string | number>(props: {
  readonly label: string;
  readonly value: T;
  readonly options: readonly (readonly [T, string])[];
  readonly onValue: (value: T) => void;
}): JSX.Element {
  return (
    <label class="oth-number">
      <span>{props.label}</span>
      <select
        value={String(props.value)}
        onChange={(event) => {
          const found = props.options.find(
            ([value]) => String(value) === event.currentTarget.value,
          );
          if (found !== undefined) props.onValue(found[0]);
        }}
      >
        {props.options.map(([value, label]) => (
          <option key={value} value={String(value)}>
            {label}
          </option>
        ))}
      </select>
    </label>
  );
}

function SnakeRules({ form, set }: { readonly form: Form; readonly set: Change }): JSX.Element {
  return (
    <>
      <Count
        label="Rounds"
        value={form.rounds}
        most={MAX_ROUNDS}
        onValue={(rounds) => set({ rounds: Math.max(1, rounds) })}
      />
      <Choice
        label="Order"
        value={form.snake ? "snake" : "same"}
        options={[
          ["snake", "Snake"],
          ["same", "The same each round"],
        ]}
        onValue={(order) => set({ snake: order === "snake" })}
      />
      <Choice
        label="Clock"
        value={form.seconds}
        options={CLOCKS}
        onValue={(seconds) => set({ seconds })}
      />
    </>
  );
}

function AuctionRules({ form, set }: { readonly form: Form; readonly set: Change }): JSX.Element {
  return (
    <>
      <Count
        label="Money each ($)"
        value={form.money}
        most={MAX_MONEY}
        onValue={(money) => set({ money })}
      />
      <Count
        label="Smallest bid ($)"
        value={form.minBid}
        most={MAX_MONEY}
        onValue={(minBid) => set({ minBid })}
      />
      <Count
        label="Players each"
        value={form.rounds}
        most={MAX_ROUNDS}
        onValue={(rounds) => set({ rounds: Math.max(1, rounds) })}
      />
      <Choice
        label="Bid clock"
        value={form.bidSeconds}
        options={BID_CLOCKS}
        onValue={(bidSeconds) => set({ bidSeconds })}
      />
    </>
  );
}

function Rules(props: { readonly form: Form; readonly set: Change }): JSX.Element {
  const { form, set } = props;
  return (
    <>
      <div class="ot-seg oth-switch" role="group" aria-label="Kind of draft">
        {([false, true] as const).map((auction) => (
          <button
            key={String(auction)}
            type="button"
            aria-pressed={form.auction === auction}
            onClick={() => set({ auction })}
          >
            {auction ? "Auction" : "Snake"}
          </button>
        ))}
      </div>
      <div class="oth-row">
        {form.auction ? (
          <AuctionRules form={form} set={set} />
        ) : (
          <SnakeRules form={form} set={set} />
        )}
      </div>
      <fieldset class="oth-row">
        <legend>Lineup spots</legend>
        {SPOTS.map((spot: Spot) => (
          <Count
            key={spot}
            label={spot === "BN" ? "Bench" : spot}
            value={form.lineup[spot]}
            most={MAX_ROUNDS}
            onValue={(count) => set({ lineup: { ...form.lineup, [spot]: count } })}
          />
        ))}
      </fieldset>
    </>
  );
}

/** The draft the form asks for. */
function started(form: Form, now: number): Held {
  const teams = teamsIn(form.names);
  const { rounds, snake, lineup, seconds } = form;
  if (!form.auction) return newDraft({ teams, rounds, snake, lineup, seconds }, now);
  return newAuction({
    teams,
    money: teams.map(() => form.money),
    minBid: form.minBid,
    spots: rounds,
    lineup,
    seconds: form.bidSeconds,
  });
}

/** What a league's rules change in the form. */
function filledFrom(form: Form, rules: LeagueRules | null): Partial<Form> {
  if (rules === null) return {};
  const { lineup, rounds, snake, auction, budget } = rules;
  return { lineup, rounds, snake, auction, money: auction ? budget : form.money };
}

export interface SetupProps {
  readonly now: () => number;
  readonly onStart: (draft: Held) => void;
  readonly storage: TextStore;
  /** The server, for reading a league's names; absent: no button. */
  readonly door?: { readonly serverUrl: string; readonly fetch: LeagueFetch } | undefined;
}

/** The form, started from the order just drawn, and the line saying where it came from. */
function useForm(storage: TextStore, now: () => number) {
  const drawn = useDrawn(storage, now);
  const [form, setForm] = useState<Form>(() =>
    drawn === null ? FRESH : { ...FRESH, names: drawn.names.join("\n") },
  );
  const [note, setNote] = useState(() => (drawn === null ? "" : drawnNote(drawn.at)));
  return { form, setForm, note, setNote };
}

export function SetupView(props: SetupProps): JSX.Element {
  const { form, setForm, note, setNote } = useForm(props.storage, props.now);
  const set = (change: Partial<Form>): void => setForm((was) => ({ ...was, ...change }));
  const [filled, setFilled] = useState<string | null>(null);
  const problem = problemWith(form.names);
  const start = (): void => props.onStart(started(form, props.now()));
  return (
    <div class="oth-setup">
      {props.door !== undefined && (
        <FillIn
          {...props.door}
          storage={props.storage}
          guard={form.names !== FRESH.names && form.names !== filled}
          onFill={({ names, rules }, line) => {
            set({ names, ...filledFrom(form, rules) });
            setFilled(names);
            setNote(line);
          }}
        />
      )}
      {note !== "" && (
        <p class="oth-note" role="status">
          {note}
        </p>
      )}
      <label class="oth-names">
        <span>
          Teams, one a line, in {form.auction ? "the order they name players" : "draft order"} (
          {teamsIn(form.names).length})
        </span>
        <textarea
          rows={12}
          value={form.names}
          onInput={(event) => {
            set({ names: event.currentTarget.value });
            setNote("");
          }}
        />
      </label>
      <Rules form={form} set={set} />
      <p class="oth-note">
        {form.auction
          ? "Add kept players with their prices, and change a team's money, once you start."
          : "Kept players and traded picks go straight on the board: tap their square before the first pick."}
      </p>
      {problem !== null && <p role="alert">{problem}</p>}
      <div class="oth-row">
        <button
          type="button"
          class="ot-btn"
          data-kind="primary"
          disabled={problem !== null}
          onClick={start}
        >
          Start the draft
        </button>
        <OpenFile onDraft={props.onStart} />
      </div>
    </div>
  );
}
