/** The chosen entry: this week's best choices, the plan and the grid. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { WinChancesOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { clubName } from "../nflstandings/words";
import { ClubLink } from "../site/ClubLink";
import { ClubLogo } from "../teams/ClubLogo";
import { Grid } from "./Grid";
import { loadEntries, MAX_ENTRIES, saveEntries, toggle } from "./keep";
import { chancesOf } from "./load";
import { bestChoices, fillPlan, throughChance, WEEKS, type Chances, type Picks } from "./plan";
import { nextWords, percent } from "./words";

function ThisWeek(props: {
  readonly chances: Chances;
  readonly picks: Picks;
  readonly week: number;
  readonly onPick: (week: number, team: string) => void;
}): JSX.Element {
  const { chances, picks, week } = props;
  const choices = useMemo(() => bestChoices(chances, picks, week), [chances, picks, week]);
  return (
    <section class="ots-card onv-card" aria-labelledby="onv-week">
      <h2 id="onv-week">This week: week {week}</h2>
      <ol class="onv-choices">
        {choices.map(({ team, chance, nextGood }) => (
          <li key={team}>
            <ClubLink code={team}>
              <ClubLogo code={team} />
              <b>{clubName(team)}</b>
            </ClubLink>
            <span>
              <b>{percent(chance)}</b>
              <small>{nextWords(nextGood)}</small>
            </span>
            <button
              type="button"
              class="ot-btn"
              aria-label={`${picks.get(week) === team ? "Picked" : "Pick"} ${team}`}
              onClick={() => props.onPick(week, team)}
            >
              {picks.get(week) === team ? "Picked" : "Pick"}
            </button>
          </li>
        ))}
      </ol>
      <p class="onv-note">
        In a big pool the best chance isn't always the best pick, since others have it too.
      </p>
    </section>
  );
}

function Entries(props: {
  readonly count: number;
  readonly at: number;
  readonly onPick: (at: number) => void;
  readonly onAdd: () => void;
  readonly onRemove: () => void;
}): JSX.Element {
  return (
    <div class="onv-bar" role="group" aria-label="Your entries">
      {Array.from({ length: props.count }, (_, i) => (
        <button
          key={i}
          type="button"
          class="ot-btn"
          aria-pressed={i === props.at}
          onClick={() => props.onPick(i)}
        >
          Entry {i + 1}
        </button>
      ))}
      {props.count < MAX_ENTRIES && (
        <button type="button" class="ot-btn" onClick={props.onAdd}>
          Add an entry
        </button>
      )}
      {props.count > 1 && (
        <button type="button" class="ot-btn" onClick={props.onRemove}>
          Remove this one
        </button>
      )}
    </div>
  );
}

function useEntries(storage: TextStore, season: number) {
  const [entries, setEntries] = useState(() => loadEntries(storage, season));
  const [at, setAt] = useState(0);
  const keep = (next: Picks[]): void => {
    saveEntries(storage, season, next);
    setEntries(next);
  };
  const picks = entries[at] ?? new Map<number, string>();
  return {
    picks,
    count: entries.length,
    at,
    setAt,
    set: (next: Picks) => keep(entries.map((old, i) => (i === at ? next : old))),
    add: () => {
      keep([...entries, new Map()]);
      setAt(entries.length);
    },
    remove: () => {
      keep(entries.filter((_, i) => i !== at));
      setAt(Math.max(0, at - 1));
    },
  };
}

export function Board(props: { readonly data: WinChancesOut; readonly storage: TextStore }) {
  const { data } = props;
  const chances = useMemo(() => chancesOf(data), [data]);
  const entry = useEntries(props.storage, data.season);
  const [past, setPast] = useState(false);
  const from = past ? 1 : data.week;
  const weeks = Array.from({ length: WEEKS - from + 1 }, (_, i) => from + i);
  const pick = (week: number, team: string): void => entry.set(toggle(entry.picks, week, team));
  const through = throughChance(chances, entry.picks, data.week);
  return (
    <>
      <Entries
        count={entry.count}
        at={entry.at}
        onPick={entry.setAt}
        onAdd={entry.add}
        onRemove={entry.remove}
      />
      {data.status === "open" && (
        <ThisWeek chances={chances} picks={entry.picks} week={data.week} onPick={pick} />
      )}
      <div class="onv-bar">
        {data.status === "open" && (
          <button
            type="button"
            class="ot-btn"
            data-kind="primary"
            onClick={() => entry.set(fillPlan(chances, entry.picks, data.week))}
          >
            Plan it for me
          </button>
        )}
        <button type="button" class="ot-btn" onClick={() => entry.set(new Map())}>
          Clear used
        </button>
        {data.week > 1 && (
          <button type="button" class="ot-btn" aria-pressed={past} onClick={() => setPast(!past)}>
            Past weeks
          </button>
        )}
      </div>
      {through !== null && data.status === "open" && (
        <p role="status">
          Chance your picks from week {data.week} on all win: <b>{percent(through)}</b>
        </p>
      )}
      <Grid clubs={data.clubs} weeks={weeks} now={data.week} picks={entry.picks} onPick={pick} />
      <p class="onv-note">
        Our estimate from the games' point spreads, not a promise. Tap a club in a week to use it
        there; tap again to take it back.
      </p>
    </>
  );
}
