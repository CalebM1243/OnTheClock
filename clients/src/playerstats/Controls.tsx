/** What is asked for: the season, the weeks, who and how; then the ways to narrow it. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { PlayerStatsOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import type { View, Who } from "./address";
import { saidOf } from "./columns";
import type { Per, Position, Scoring } from "./load";

const POSITIONS: readonly (readonly [Position, string])[] = [
  ["all", "All"],
  ["QB", "QB"],
  ["RB", "RB"],
  ["WR", "WR"],
  ["TE", "TE"],
  ["FLEX", "Flex"],
];
const PERS: readonly (readonly [Per, string])[] = [
  ["total", "Total"],
  ["game", "A game"],
];
const SCORINGS: readonly (readonly [Scoring, string])[] = [
  ["ppr", "PPR"],
  ["half", "Half PPR"],
  ["std", "Standard"],
];
const SHOWS = [
  ["table", "Table"],
  ["chart", "Chart"],
] as const;
const WHOS: readonly (readonly [Who, string])[] = [
  ["all", "Everyone"],
  ["mine", "My players"],
  ["free", "Free in my league"],
];

export type Change = (change: Partial<View>) => void;

export function Chips<T extends string>(props: {
  readonly label: string;
  readonly options: readonly (readonly [T, string])[];
  readonly value: T;
  readonly onPick: (value: T) => void;
}): JSX.Element {
  return (
    <div class="ot-chips" role="group" aria-label={props.label}>
      {props.options.map(([value, text]) => (
        <button
          key={value}
          type="button"
          aria-pressed={props.value === value}
          onClick={() => props.onPick(value)}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

const range = (from: number, to: number): number[] =>
  Array.from({ length: Math.max(0, to - from + 1) }, (_, i) => from + i);

function Pick(props: {
  readonly label: string;
  readonly value: number;
  readonly options: readonly number[];
  readonly words?: (value: number) => string;
  readonly onPick: (value: number) => void;
}): JSX.Element {
  return (
    <label class="otps-pick">
      <span>{props.label}</span>
      <select
        value={String(props.value)}
        onChange={(e) => props.onPick(Number(e.currentTarget.value))}
      >
        {props.options.map((option) => (
          <option key={option} value={String(option)}>
            {props.words?.(option) ?? option}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Weeks of this season only: older ones are kept as whole seasons. */
function Weeks(props: {
  readonly view: View;
  readonly latest: number;
  readonly onPick: Change;
}): JSX.Element {
  const { view, latest, onPick } = props;
  const to = view.last4 ? latest : Math.min(view.to ?? latest, latest);
  const from = view.last4 ? Math.max(1, latest - 3) : Math.min(view.from ?? 1, to);
  const weeks = range(1, latest);
  return (
    <>
      <Pick
        label="From week"
        value={from}
        options={weeks}
        onPick={(week) =>
          onPick({ last4: false, from: week, to: to < week || to === latest ? null : to })
        }
      />
      <Pick
        label="To week"
        value={to}
        options={weeks}
        onPick={(week) =>
          onPick({ last4: false, to: week === latest ? null : week, from: Math.min(from, week) })
        }
      />
      <button
        type="button"
        class="ot-btn otps-last"
        aria-pressed={view.last4}
        onClick={() => onPick({ last4: !view.last4, from: null, to: null })}
      >
        Last 4
      </button>
    </>
  );
}

export function Pickers(props: {
  readonly view: View;
  readonly scoring: Scoring;
  readonly stats: PlayerStatsOut;
  readonly onPick: Change;
}): JSX.Element {
  const { view, stats, onPick } = props;
  const season = view.season ?? stats.lastSeason;
  const seasons = range(stats.firstSeason, stats.lastSeason).reverse();
  const thisSeason = season === stats.lastSeason && stats.latestWeek > 0;
  // On a phone the choices made once stand behind a button that says how they are set.
  const [open, setOpen] = useState(false);
  const scoring = SCORINGS.find(([one]) => one === props.scoring)?.[1] ?? "PPR";
  const per = PERS.find(([one]) => one === view.per)?.[1] ?? "Total";
  return (
    <div class="otps-row otps-choices" data-open={open}>
      <Pick
        label="Season"
        value={season}
        options={seasons}
        onPick={(year) => onPick({ season: year === stats.lastSeason ? null : year, last4: false })}
      />
      {thisSeason && <Weeks view={view} latest={stats.latestWeek} onPick={onPick} />}
      <Chips
        label="Position"
        options={POSITIONS}
        value={view.position}
        onPick={(position) => onPick({ position })}
      />
      <Chips
        label="Table or chart"
        options={SHOWS}
        value={view.chart ? "chart" : "table"}
        onPick={(show) => onPick({ chart: show === "chart" })}
      />
      {!view.chart && (
        <div class="ot-chips">
          <button
            type="button"
            aria-label="More numbers"
            aria-pressed={view.more}
            onClick={() => onPick({ more: !view.more })}
          >
            More
          </button>
        </div>
      )}
      <button
        type="button"
        class="ot-btn otps-more"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {`${scoring}, ${per.toLowerCase()}`}
        <Icon name="chevron-down" size={16} />
      </button>
      <Chips
        label="Total or a game"
        options={PERS}
        value={view.per}
        onPick={(per) => onPick({ per })}
      />
      <label class="otps-pick otps-scoring">
        <span>Scoring</span>
        <select
          value={props.scoring}
          onChange={(e) => onPick({ scoring: e.currentTarget.value as Scoring })}
        >
          {SCORINGS.map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

export function Narrow(props: {
  readonly view: View;
  /** Whether a league is chosen, so that players can be told apart. */
  readonly league: boolean;
  /** A chart rings who is typed; it has no "At least". */
  readonly chart?: boolean;
  readonly onPick: Change;
}): JSX.Element {
  const { view, onPick } = props;
  return (
    <div class="otps-row">
      <label class="otps-pick otps-find">
        <span>Name in this list</span>
        <input type="search" value={view.q} onInput={(e) => onPick({ q: e.currentTarget.value })} />
      </label>
      {view.sort !== "name" && props.chart !== true && (
        <label class="otps-pick otps-least">
          <span>At least, {saidOf(view.sort).toLowerCase()}</span>
          <input
            type="number"
            inputMode="decimal"
            value={view.min ?? ""}
            onInput={(e) => {
              const typed = e.currentTarget.value;
              onPick({ min: typed === "" ? null : Number(typed) });
            }}
          />
        </label>
      )}
      {props.league && (
        <Chips
          label="Whose players"
          options={WHOS}
          value={view.who}
          onPick={(who) => onPick({ who })}
        />
      )}
    </div>
  );
}
