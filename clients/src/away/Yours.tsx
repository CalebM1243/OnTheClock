/** The page for a league it is for: when it drafts, the list to type in, and what happens
 * if nothing is set. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { PlanRound } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { PlanServer } from "../board/plan/load";
import { leagueKey, planRows, roundOf } from "../board/plan/model";
import { useOwnPicks } from "../board/plan/use-own-picks";
import { siteName } from "../league/platform-link";
import type { LeagueSetup } from "../site/league-setup";
import { dateWords, type Facts } from "../site/ready";
import {
  ESPN_CLOSES_MS,
  espnPosition,
  listText,
  loadTicks,
  roundPosition,
  saveTicks,
  type Entry,
  type Lines,
} from "./model";
import { SITES } from "./words";

export interface YoursProps {
  readonly site: "espn" | "sleeper";
  readonly league: string;
  readonly link: string | null;
  readonly setup: LeagueSetup;
  readonly facts: Facts | undefined;
  readonly storage: TextStore;
  readonly now: number;
  readonly lines: Lines;
  readonly rounds: readonly PlanRound[];
  readonly server: PlanServer;
}

/** When the draft is, and until when the site takes changes. */
export function whenWords(
  site: "espn" | "sleeper",
  date: number | null,
  now: number,
  timeZone?: string,
): { readonly draft: string; readonly until: string } {
  if (date === null) {
    return {
      draft: "We don't know when your league drafts.",
      until: "Press Change above and fill in your league again to add the date.",
    };
  }
  const draft = `Your draft: ${dateWords(date, timeZone)}`;
  if (site === "sleeper") {
    return {
      draft,
      until:
        now > date
          ? "The draft has started."
          : "Your queue can be filled and changed until the draft starts.",
    };
  }
  const closes = date - ESPN_CLOSES_MS;
  return {
    draft,
    until:
      now > closes
        ? `ESPN stopped taking changes at ${dateWords(closes, timeZone)}.`
        : `ESPN takes changes until ${dateWords(closes, timeZone)}.`,
  };
}

export function Yours(props: YoursProps): JSX.Element {
  const { site, lines, rounds, setup, facts, now } = props;
  const words = SITES[site];
  const when = whenWords(site, facts?.dateMs ?? null, now);
  const own = useOwnPicks(setup, props.server, props.storage);
  const rows = planRows(setup, own);
  const first = rows.flatMap((row) => row.picks ?? [])[0];
  if (lines.entries.length === 0) return <Empty unknown={lines.unknown} />;
  return (
    <>
      <section class="ots-card otaw-when" aria-labelledby="otaw-when">
        <h2 id="otaw-when">{props.league}</h2>
        <p>
          <strong>{when.draft}</strong>
        </p>
        <p>{when.until}</p>
      </section>
      <List {...props} first={first} short={lines.entries.length < rows.length ? rows.length : 0} />
      {site === "espn" && (
        <Espn rows={rows.map((row) => row.round)} rounds={rounds} setup={setup} />
      )}
      <section class="ots-card" aria-labelledby="otaw-nothing">
        <h2 id="otaw-nothing">If you set nothing</h2>
        <p>{words.nothing}</p>
        <p class="otaw-note">
          This is a list to type in. We set nothing on {siteName(site)} for you.
        </p>
      </section>
    </>
  );
}

function Empty(props: { readonly unknown: number }): JSX.Element {
  return (
    <section class="ots-card">
      <p>
        {props.unknown > 0
          ? "We can't name the players on your list right now. Add some on the Board."
          : "This page makes your list from My plan and My list. Add players to either on the Board first."}
      </p>
      <p class="otaw-actions">
        <a class="ot-btn" data-kind="primary" href="/app/board/#my-plan">
          Open the Board
        </a>
      </p>
    </section>
  );
}

function List(
  props: YoursProps & { readonly first: number | undefined; readonly short: number },
): JSX.Element {
  const { site, lines, storage, facts, now, first } = props;
  const words = SITES[site];
  const key = leagueKey(props.setup.source);
  const season = new Date(facts?.dateMs ?? now).getFullYear();
  const [ticks, setTicks] = useState(() => loadTicks(storage, key, season));
  const done = lines.entries.filter((e) => ticks.has(e.id)).length;
  const tick = (id: string, on: boolean): void => {
    const next = new Set(ticks);
    if (on) next.add(id);
    else next.delete(id);
    saveTicks(storage, key, season, next);
    setTicks(next);
  };
  return (
    <section class="ots-card" aria-labelledby="otaw-list">
      <h2 id="otaw-list">{words.list}</h2>
      <p>{words.how}</p>
      <p role="status">
        {done} of {lines.entries.length} entered
      </p>
      <p class="otaw-actions">
        <Copy list={lines.entries} />
        {props.link !== null && (
          <a class="ot-btn" href={props.link} target="_blank" rel="noreferrer">
            Open {words.name}
          </a>
        )}
      </p>
      {props.short > 0 && (
        <p class="otaw-note">
          Your list holds {lines.entries.length} {lines.entries.length === 1 ? "player" : "players"}
          , and the draft has {props.short} rounds. <a href="/app/board/">Add more on the Board</a>.
        </p>
      )}
      {lines.unknown > 0 && (
        <p class="otaw-note">
          {lines.unknown} more on your list {lines.unknown === 1 ? "isn't" : "aren't"} known here.
        </p>
      )}
      <ol class="otaw-list">
        {lines.entries.map((entry, i) => (
          <Line
            key={entry.id}
            entry={entry}
            n={i + 1}
            done={ticks.has(entry.id)}
            gone={first !== undefined && entry.adp !== null && entry.adp < first - 1 ? first : null}
            onTick={(on) => tick(entry.id, on)}
          />
        ))}
      </ol>
    </section>
  );
}

function Line(props: {
  readonly entry: Entry;
  readonly n: number;
  readonly done: boolean;
  /** Your first pick, when he is usually taken before it. */
  readonly gone: number | null;
  readonly onTick: (on: boolean) => void;
}): JSX.Element {
  const { entry } = props;
  return (
    <li data-done={props.done ? "" : undefined}>
      <label>
        <input
          type="checkbox"
          checked={props.done}
          onChange={(event) => props.onTick((event.target as HTMLInputElement).checked)}
        />
        <span class="otaw-n">{props.n}</span>
        <span class="otaw-who">
          <strong>{entry.name}</strong>
          <small>
            {[entry.position, entry.team].filter(Boolean).join(" · ")}
            {props.gone !== null && ` · usually gone before your pick ${props.gone}`}
          </small>
        </span>
      </label>
    </li>
  );
}

function Copy(props: { readonly list: readonly Entry[] }): JSX.Element {
  const [said, setSaid] = useState("");
  const copy = async (): Promise<void> => {
    try {
      await navigator.clipboard.writeText(listText(props.list));
      setSaid("Copied");
    } catch {
      setSaid("Couldn't copy");
    }
  };
  return (
    <>
      <button type="button" class="ot-btn" data-kind="primary" onClick={() => void copy()}>
        Copy the list
      </button>
      <span role="status">{said}</span>
    </>
  );
}

const SPOTS: Readonly<Record<string, string>> = {
  QB: "Quarterback",
  RB: "Running back",
  WR: "Wide receiver",
  TE: "Tight end",
  FLEX: "Flex",
  SUPER_FLEX: "Superflex",
  WRRB_FLEX: "RB or WR",
  REC_FLEX: "WR or TE",
  K: "Kicker",
  DEF: "D/ST",
  BN: "Bench",
};

/** ESPN's other two settings: a position for each round, and the least and most of each. */
function Espn(props: {
  readonly rows: readonly number[];
  readonly rounds: readonly PlanRound[];
  readonly setup: LeagueSetup;
}): JSX.Element {
  const spots = Object.entries(props.setup.slots).filter(([, n]) => (n ?? 0) > 0);
  const chosen = props.rows.flatMap((round) => {
    const position = roundPosition(roundOf(props.rounds, round));
    return position === null ? [] : ([[round, position]] as const);
  });
  return (
    <section class="ots-card" aria-labelledby="otaw-espn">
      <h2 id="otaw-espn">Rounds and limits</h2>
      <p>
        {chosen.length === 0
          ? "Your plan names no single position for a round, so leave every round on ESPN's choice."
          : "On the same page, choose these rounds' positions. Leave the others on ESPN's choice."}
      </p>
      {chosen.length > 0 && (
        <ol class="otaw-rounds">
          {chosen.map(([round, position]) => (
            <li key={round}>
              <span>Round {round}</span>
              <strong>{espnPosition(position)}</strong>
            </li>
          ))}
        </ol>
      )}
      <p>Set your own least and most for each position. Your league's starting spots:</p>
      <ul class="otaw-rounds">
        {spots.map(([slot, n]) => (
          <li key={slot}>
            <span>{SPOTS[slot] ?? slot}</span>
            <strong>{n}</strong>
          </li>
        ))}
      </ul>
    </section>
  );
}
