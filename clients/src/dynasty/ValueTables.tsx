/**
 * The chart itself: every player on the dynasty list with his value (filtered by name
 * and position), and the rookie picks' values by round.
 */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import type { DynastyValuedPlayer, DynastyTradeValues } from "../core/api.gen";
import { shortText, upTo, useKept } from "../site/keep-choice";
import { useAddedRows } from "../ui/added-rows";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { Tap } from "../player/Tap";
import { NO_ROOKIES } from "../core/no-rookies";
import { tappedDynasty } from "./facts";
import { Move } from "./Move";
import { ValueCurve } from "./ValueCurve";

export const SHOWN = 150;
/** Rows shown at first, and added by each "Show more". */
export const PAGE = 50;
const POSITIONS = ["All", "QB", "RB", "WR", "TE", "Rookies"] as const;
const SLOTS_SHOWN = [1, 3, 6, 9, 12] as const;

const isRookie = (p: DynastyValuedPlayer, position: string): boolean =>
  position === "Rookies" && p.rookie === true;

export function filterPlayers(
  players: readonly DynastyValuedPlayer[],
  text: string,
  position: string,
  limit = SHOWN,
): DynastyValuedPlayer[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  return players
    .filter((p) => position === "All" || p.position === position || isRookie(p, position))
    .filter((p) => words.every((w) => p.name.toLowerCase().includes(w)))
    .slice(0, limit);
}

/** Where the market's value goes: how far it has fallen by place 12 and place 36. */
export function curveHeadline(players: readonly DynastyValuedPlayer[]): string {
  const first = players[0];
  const twelfth = players[11];
  if (first === undefined || twelfth === undefined || first.value <= 0) return "";
  const kept = Math.round((twelfth.value / first.value) * 100);
  return `By the 12th player on the list a player is worth ${kept}% of the first`;
}

/** The player values: search, position and format in one row, then the list and the
 * value curve under it. */
export function ValueList(props: {
  readonly values: DynastyTradeValues;
  /** The format choice, placed in the filter row. */
  readonly choice: ComponentChildren;
  /** The person's own players' ids. */
  readonly mine?: ReadonlySet<string>;
}): JSX.Element {
  return (
    <div class="ots-beside">
      <PlayerTable players={props.values.players} choice={props.choice} mine={props.mine} />
      <section class="ots-card" aria-labelledby="otdy-curve">
        <header class="ots-head">
          <h2 id="otdy-curve">Value by place on the list</h2>
          <p class="ots-headline">{curveHeadline(props.values.players)}</p>
          <p class="ots-head-sub">
            Point at the chart, or touch it, to see who sits at that place.
          </p>
        </header>
        <ValueCurve players={props.values.players} />
      </section>
    </div>
  );
}

function PlayerRows(props: {
  readonly shown: readonly DynastyValuedPlayer[];
  readonly all: readonly DynastyValuedPlayer[];
  readonly topValue: number;
  readonly mine: ReadonlySet<string> | undefined;
}): JSX.Element {
  const { shown, all, topValue, mine } = props;
  return (
    <table class="otdy-list" aria-label="Player values">
      <thead class="ot-sr">
        <tr>
          <th scope="col">Rank</th>
          <th scope="col">Player</th>
          <th scope="col">Value</th>
        </tr>
      </thead>
      <tbody>
        {shown.map((p) => (
          <tr key={p.playerId}>
            <td class="otdy-rank">
              {p.place}
              <Move player={p} />
            </td>
            <td>
              {/* Not the row: Safari before 2026 takes no `position` on a table row. */}
              <PlayerCell
                class="ot-taps"
                player={{
                  playerId: p.playerId,
                  name: p.name,
                  position: p.position,
                  team: p.team ?? "FA",
                }}
                source="sleeper"
                pic={
                  <Tap
                    player={tappedDynasty(p, all)}
                    pic={<PlayerPic source="sleeper" player={{ ...p, team: p.team ?? "FA" }} />}
                  />
                }
              >
                {mine?.has(p.playerId) === true && <span class="otdy-mine">Yours</span>}
              </PlayerCell>
            </td>
            <td class="otdy-valcell">
              <div class="otdy-worth">
                <strong>{p.value.toFixed(0)}</strong>
                <span class="otdy-bar" aria-hidden="true">
                  <i style={{ width: `${Math.round((p.value / topValue) * 100)}%` }} />
                </span>
              </div>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function PlayerTable(props: {
  readonly players: readonly DynastyValuedPlayer[];
  readonly choice: ComponentChildren;
  readonly mine: ReadonlySet<string> | undefined;
}): JSX.Element {
  const [text, setText] = useState("");
  const [position, setPosition] = useKept<string>("dynasty.position", shortText, "All");
  const [limit, setLimit] = useKept("dynasty.limit", upTo(5_000), PAGE);
  const all = filterPlayers(props.players, text, position, props.players.length);
  const shown = all.slice(0, limit);
  const goToAdded = useAddedRows(shown.length);
  const topValue = Math.max(1, ...props.players.map((p) => p.value));
  return (
    <section class="ots-card" aria-label="Player values">
      <div class="otdy-filters">
        <label>
          Find a player
          <input
            type="search"
            value={text}
            maxLength={60}
            placeholder="Name"
            onInput={(event) => {
              setText((event.target as HTMLInputElement).value);
              setLimit(PAGE);
            }}
          />
        </label>
        <label>
          Position
          <select
            value={position}
            onChange={(event) => {
              setPosition((event.target as HTMLSelectElement).value);
              setLimit(PAGE);
            }}
          >
            {POSITIONS.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </label>
        {props.choice}
      </div>
      <PlayerRows shown={shown} all={props.players} topValue={topValue} mine={props.mine} />
      {shown.length === 0 ? (
        <p class="ots-meaning">
          {position === "Rookies" && !props.players.some((p) => p.rookie === true)
            ? NO_ROOKIES
            : "No player matches."}
        </p>
      ) : null}
      {all.length > shown.length && (
        <button
          type="button"
          class="ot-btn otdy-more"
          onClick={(event) => {
            goToAdded(event.currentTarget, shown.length);
            setLimit(limit + PAGE);
          }}
        >
          Show more
        </button>
      )}
    </section>
  );
}

export function PickTable(props: { readonly values: DynastyTradeValues }): JSX.Element {
  const { picks } = props.values;
  const value = (round: number, slot: number | null): string =>
    (picks.find((p) => p.round === round && p.slot === slot)?.value ?? 0).toFixed(0);
  return (
    <section class="ots-card" aria-labelledby="otdy-picks">
      <h2 id="otdy-picks">Rookie pick values</h2>
      <p class="ots-meaning">
        What rookies taken at each pick of past rookie drafts really scored above a starter in their
        first three seasons ({props.values.teams}-team rounds). Rookie classes vary a lot from year
        to year, so read these as rough.
      </p>
      <table class="otdy-picktable" tabIndex={0} aria-label="Rookie pick values">
        <thead>
          <tr>
            <th scope="col">Round</th>
            <th scope="col">
              <span class="otdy-long">Unknown pick</span>
              <span class="otdy-short" aria-hidden="true">
                Any
              </span>
            </th>
            {SLOTS_SHOWN.map((s) => (
              <th key={s} scope="col">
                <span class="otdy-long">Pick {s}</span>
                <span class="otdy-short" aria-hidden="true">
                  {s}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[1, 2, 3, 4].map((round) => (
            <tr key={round}>
              <th scope="row">{round}</th>
              <td>{value(round, null)}</td>
              {SLOTS_SHOWN.map((s) => (
                <td key={s}>{value(round, s)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
