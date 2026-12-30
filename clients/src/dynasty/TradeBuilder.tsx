/**
 * The trade checker: two sides, each a list of players (found by name) and rookie
 * picks; the server values both and says which gets more, and how often a lead that
 * size really held up on seasons the chart never saw.
 */
import { plainProblem } from "../site/Problem";
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { Icon } from "../site/Icon";
import { PlayerPic } from "../ui/PlayerPic";
import { Tap } from "../player/Tap";
import { type Carried, keptNames } from "../core/trade-carry";
import { fill, type Filled } from "./carried";
import { tappedDynasty } from "./facts";
import type { DynastyValuedPlayer, DynastyTradeOut, DynastyTradeValues } from "../core/api.gen";
import {
  type Checked,
  checkTrade,
  type DynastyFetch,
  type PickChoice,
  type SideChoice,
} from "./load";

export const MAX_ITEMS = 12;
const MATCHES = 6;
const SIDE_NAMES = ["You give", "You get"] as const;

interface Side {
  readonly players: readonly DynastyValuedPlayer[];
  readonly picks: readonly PickChoice[];
}

const EMPTY: Side = { players: [], picks: [] };

export interface TradeBuilderProps {
  readonly values: DynastyTradeValues;
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: DynastyFetch;
  readonly thisYear: number;
  /** Told when a player or pick is in the trade, or none is. */
  readonly onInTrade?: (inTrade: boolean) => void;
  /** Both sides as an address brought them (#3200). */
  readonly carried?: Carried | null;
}

export function TradeBuilder(props: TradeBuilderProps): JSX.Element {
  const [brought] = useState(() => broughtBy(props));
  const [sides, setSides] = useState<readonly [Side, Side]>(() => sidesOf(brought));
  const [checked, setChecked] = useState<Checked | null>(null);
  const [busy, setBusy] = useState(false);
  // Counted up by every change: an answer about the trade before it is never shown.
  const version = useRef(0);

  const change = (index: 0 | 1, side: Side): void => {
    version.current += 1;
    setSides(index === 0 ? [side, sides[1]] : [sides[0], side]);
    setChecked(null);
  };
  const check = (): void => {
    setBusy(true);
    const asked = version.current;
    const choices: [SideChoice, SideChoice] = [choice(sides[0]), choice(sides[1])];
    void checkTrade(props.fetch, props.serverUrl, props.token, props.values.format, choices)
      .then((answer) => {
        if (version.current === asked) setChecked(answer);
      })
      .finally(() => setBusy(false));
  };
  // Any change to the sides clears the answer, so these are the picks it was about.
  const laterPicks = sides.some((side) => side.picks.some((p) => p.season > props.thisYear));
  const empty = sides.every((s) => s.players.length + s.picks.length === 0);
  const { onInTrade } = props;
  useEffect(() => onInTrade?.(!empty), [empty]);
  // Once: a trade that came whole is checked by itself.
  useEffect(() => {
    if (brought?.whole === true) check();
  }, []);

  return (
    <div class="otdy-checker">
      <div class="otdy-sides">
        {([0, 1] as const).map((index) => (
          <SideEditor
            key={index}
            name={SIDE_NAMES[index]}
            side={sides[index]}
            values={props.values}
            thisYear={props.thisYear}
            onChange={(side) => change(index, side)}
          />
        ))}
      </div>
      {typeof brought?.missing === "string" && <p class="ots-meaning">{brought.missing}</p>}
      <button type="button" class="otdy-check" disabled={empty || busy} onClick={check}>
        {busy ? "Checking…" : "Check the trade"}
      </button>
      {checked === null ? null : <Verdict checked={checked} laterPicks={laterPicks} />}
      {brought !== null && (
        <a class="ot-btn otdy-back" href="/app/league/#trade">
          Back to this season's check
        </a>
      )}
    </div>
  );
}

function broughtBy(props: TradeBuilderProps): Filled | null {
  const { carried } = props;
  if (carried === null || carried === undefined) return null;
  return fill(
    props.values.players,
    carried,
    keptNames(() => sessionStorage),
  );
}

function sidesOf(brought: Filled | null): readonly [Side, Side] {
  if (brought === null) return [EMPTY, EMPTY];
  return [
    { players: brought.give, picks: [] },
    { players: brought.get, picks: [] },
  ];
}

function choice(side: Side): SideChoice {
  return { players: side.players.map((p) => p.playerId), picks: side.picks };
}

/** What is on one side so far, each with a button that takes it off. */
function Chosen(props: {
  readonly side: Side;
  readonly values: DynastyTradeValues;
  readonly onChange: (side: Side) => void;
}): JSX.Element {
  const { side, onChange, values } = props;
  return (
    <ul class="otdy-items">
      {side.players.map((player) => (
        <li key={player.playerId} class="ot-taps">
          <Tap
            player={tappedDynasty(player, values.players)}
            pic={
              <PlayerPic
                player={{
                  playerId: player.playerId,
                  name: player.name,
                  position: player.position,
                  team: player.team ?? null,
                }}
                source="sleeper"
              />
            }
          />
          <span>
            {player.name} <small>{player.position}</small>
          </span>
          <strong>{player.value.toFixed(0)}</strong>
          <button
            type="button"
            aria-label={`Remove ${player.name}`}
            onClick={() => onChange({ ...side, players: side.players.filter((p) => p !== player) })}
          >
            <Icon name="x" />
          </button>
        </li>
      ))}
      {side.picks.map((pick, index) => (
        <li key={`pick-${index}`} class="otdy-pickrow">
          <span>{pickLabel(pick)}</span>
          <strong>{pickValue(props.values, pick).toFixed(0)}</strong>
          <button
            type="button"
            aria-label={`Remove ${pickLabel(pick)}`}
            onClick={() => onChange({ ...side, picks: side.picks.filter((_, i) => i !== index) })}
          >
            <Icon name="x" />
          </button>
        </li>
      ))}
    </ul>
  );
}

function SideEditor(props: {
  readonly name: string;
  readonly side: Side;
  readonly values: DynastyTradeValues;
  readonly thisYear: number;
  readonly onChange: (side: Side) => void;
}): JSX.Element {
  const { side, onChange } = props;
  const full = side.players.length + side.picks.length >= MAX_ITEMS;
  const taken = new Set(side.players.map((p) => p.playerId));
  const [adding, setAdding] = useState<"player" | "pick" | null>(null);
  const id = `otdy-${props.name.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <section class="ots-card otdy-side" aria-labelledby={id}>
      <h2 id={id}>{props.name}</h2>
      <Chosen side={side} values={props.values} onChange={onChange} />
      {full && <p class="ots-meaning">{MAX_ITEMS} items is the most one side can hold.</p>}
      <div class="otdy-adders">
        {(["player", "pick"] as const).map((kind) => (
          <button
            key={kind}
            type="button"
            class="ot-btn"
            aria-expanded={adding === kind}
            aria-label={`Add a ${kind}: ${props.name}`}
            disabled={full}
            onClick={() => setAdding(adding === kind ? null : kind)}
          >
            Add a {kind}
          </button>
        ))}
      </div>
      {adding === "player" && (
        <PlayerSearch
          label={`Player for ${props.name.toLowerCase()}`}
          players={props.values.players}
          exclude={taken}
          disabled={full}
          onPick={(player) => onChange({ ...side, players: [...side.players, player] })}
        />
      )}
      {adding === "pick" && (
        <PickAdder
          thisYear={props.thisYear}
          teams={props.values.teams}
          disabled={full}
          onAdd={(pick) => onChange({ ...side, picks: [...side.picks, pick] })}
        />
      )}
    </section>
  );
}

/** Players whose name has every word typed, best first. */
export function matching(
  players: readonly DynastyValuedPlayer[],
  text: string,
  exclude: ReadonlySet<string>,
  limit = MATCHES,
): DynastyValuedPlayer[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return [];
  const found: DynastyValuedPlayer[] = [];
  for (const player of players) {
    const name = player.name.toLowerCase();
    if (!exclude.has(player.playerId) && words.every((w) => name.includes(w))) found.push(player);
    if (found.length >= limit) break;
  }
  return found;
}

function PlayerSearch(props: {
  readonly label: string;
  readonly players: readonly DynastyValuedPlayer[];
  readonly exclude: ReadonlySet<string>;
  readonly disabled: boolean;
  readonly onPick: (player: DynastyValuedPlayer) => void;
}): JSX.Element {
  const [text, setText] = useState("");
  const found = matching(props.players, text, props.exclude);
  return (
    <div class="otdy-search">
      <label>
        {props.label}
        <input
          type="search"
          value={text}
          disabled={props.disabled}
          placeholder="Name"
          autocomplete="off"
          maxLength={60}
          onInput={(event) => setText((event.target as HTMLInputElement).value)}
        />
      </label>
      {found.length === 0 ? null : (
        <ul class="otdy-found">
          {found.map((player) => (
            <li key={player.playerId}>
              <button
                type="button"
                onClick={() => {
                  props.onPick(player);
                  setText("");
                }}
              >
                {player.name} <small>{player.position}</small>{" "}
                <strong>{player.value.toFixed(0)}</strong>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function PickAdder(props: {
  readonly thisYear: number;
  readonly teams: number;
  readonly disabled: boolean;
  readonly onAdd: (pick: PickChoice) => void;
}): JSX.Element {
  const [season, setSeason] = useState(props.thisYear);
  const [round, setRound] = useState(1);
  const [slot, setSlot] = useState<number | null>(null);
  const read = (event: Event): string => (event.target as HTMLSelectElement).value;
  return (
    <div class="otdy-pick">
      <label>
        Season
        <select value={season} onChange={(e) => setSeason(Number(read(e)))}>
          {[0, 1, 2].map((ahead) => (
            <option key={ahead} value={props.thisYear + ahead}>
              {props.thisYear + ahead}
            </option>
          ))}
        </select>
      </label>
      <label>
        Round
        <select value={round} onChange={(e) => setRound(Number(read(e)))}>
          {[1, 2, 3, 4].map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>
      </label>
      <label>
        Pick
        <select
          value={slot ?? ""}
          onChange={(e) => setSlot(read(e) === "" ? null : Number(read(e)))}
        >
          <option value="">Not known yet</option>
          {Array.from({ length: props.teams }, (_, i) => i + 1).map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        disabled={props.disabled}
        onClick={() => props.onAdd({ season, round, slot })}
      >
        Add pick
      </button>
    </div>
  );
}

export function pickLabel(pick: PickChoice): string {
  return pick.slot === null
    ? `${pick.season} round ${pick.round} pick`
    : `${pick.season} pick ${pick.round}.${String(pick.slot).padStart(2, "0")}`;
}

export function pickValue(values: DynastyTradeValues, pick: PickChoice): number {
  const row = values.picks.find((p) => p.round === pick.round && p.slot === pick.slot);
  return row?.value ?? 0;
}

function Verdict(props: { readonly checked: Checked; readonly laterPicks: boolean }): JSX.Element {
  const { checked } = props;
  if (checked.kind !== "ok")
    return (
      <p class="otd-problem" role="alert">
        {checked.kind === "problem"
          ? plainProblem(checked.message).sentence
          : "Your access key didn't work."}
      </p>
    );
  return (
    <div class="otdy-verdict" role="status">
      <p class="otdy-headline">{headline(checked.trade)}</p>
      <TradeBars trade={checked.trade} />
      <p class="ots-meaning">{detail(checked.trade, props.laterPicks)}</p>
    </div>
  );
}

/** The two sides' totals as bars of one scale, so the gap can be seen. */
function TradeBars(props: { readonly trade: DynastyTradeOut }): JSX.Element {
  const [give, get] = props.trade.sides;
  const most = Math.max(1, give?.total ?? 0, get?.total ?? 0);
  const rows = [
    ["You give", give?.total ?? 0],
    ["You get", get?.total ?? 0],
  ] as const;
  return (
    <div class="otdy-bars" aria-hidden="true">
      {rows.map(([name, total]) => (
        <div key={name} class="otdy-barrow" title={`${name}: ${total.toFixed(0)}`}>
          <span>{name}</span>
          <span class="otdy-bartrack">
            <i style={{ width: `${(total / most) * 100}%` }} />
          </span>
          <b>{total.toFixed(0)}</b>
        </div>
      ))}
    </div>
  );
}

export function headline(trade: DynastyTradeOut): string {
  const [give, get] = trade.sides.map((s) => s.total.toFixed(0));
  const totals = `You give ${give}, you get ${get}.`;
  if (trade.favored === null) return `About even. ${totals}`;
  const pct = Math.round(trade.lead * 100);
  return trade.favored === 1
    ? `You get more, by ${pct}%. ${totals}`
    : `You give more, by ${pct}%. ${totals}`;
}

/** `laterPicks`: the trade holds a pick of a later season than the next rookie draft. */
export function detail(trade: DynastyTradeOut, laterPicks?: boolean): string {
  const parts: string[] = [];
  if (trade.favored === null)
    parts.push(
      "Within 10% the chart can't tell the sides apart: on past seasons it picked the " +
        "side that really scored more only a little better than a coin flip.",
    );
  else if (trade.rightShare !== null)
    parts.push(
      `On past seasons the chart never saw, the side with a lead this size really scored ` +
        `more in ${Math.round(trade.rightShare * 100)}% of made-up trades.`,
    );
  if (trade.unknown.length > 0)
    parts.push(`${trade.unknown.length} player(s) aren't on the dynasty list and count 0.`);
  // Measured on real trades (docs/DYNASTY_TRADES.md, "Real trades"): superflex only.
  parts.push(
    laterPicks && trade.format === "sf"
      ? "Later years' picks aren't marked down here. Superflex managers usually pay about " +
          "a sixth less for them."
      : "Picks are valued without a discount for being a year or two away.",
  );
  return parts.join(" ");
}
