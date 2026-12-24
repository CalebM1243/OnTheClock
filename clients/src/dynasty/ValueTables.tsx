/**
 * The chart itself: every player on the dynasty list with his value (filtered by name
 * and position), and the rookie picks' values by round.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { DynastyValuedPlayer, DynastyTradeValues } from "../core/api.gen";
import { ValueCurve } from "./ValueCurve";

export const SHOWN = 150;
const POSITIONS = ["All", "QB", "RB", "WR", "TE"] as const;
const SLOTS_SHOWN = [1, 3, 6, 9, 12] as const;

export function filterPlayers(
  players: readonly DynastyValuedPlayer[],
  text: string,
  position: string,
  limit = SHOWN,
): DynastyValuedPlayer[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  return players
    .filter((p) => position === "All" || p.position === position)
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

export function ValueTables(props: { readonly values: DynastyTradeValues }): JSX.Element {
  return (
    <>
      <section class="ots-card" aria-labelledby="otdy-curve">
        <header class="ots-head">
          <h2 id="otdy-curve" class="ots-head-kicker">
            Value by place on the list
          </h2>
          <p class="ots-headline">{curveHeadline(props.values.players)}</p>
          <p class="ots-head-sub">
            Point at the chart, or touch it, to see who sits at that place.
          </p>
        </header>
        <ValueCurve players={props.values.players} />
      </section>
      <div class="ots-two">
        <PlayerTable players={props.values.players} />
        <PickTable values={props.values} />
      </div>
    </>
  );
}

function PlayerTable(props: { readonly players: readonly DynastyValuedPlayer[] }): JSX.Element {
  const [text, setText] = useState("");
  const [position, setPosition] = useState<string>("All");
  const shown = filterPlayers(props.players, text, position);
  const topValue = Math.max(1, ...props.players.map((p) => p.value));
  return (
    <section class="ots-card" aria-labelledby="otdy-players">
      <h2 id="otdy-players" class="ots-head-kicker">
        Player values
      </h2>
      <div class="otdy-filters">
        <label>
          Find
          <input
            type="search"
            value={text}
            maxLength={60}
            placeholder="Name"
            onInput={(event) => setText((event.target as HTMLInputElement).value)}
          />
        </label>
        <label>
          Position
          <select
            value={position}
            onChange={(event) => setPosition((event.target as HTMLSelectElement).value)}
          >
            {POSITIONS.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </label>
      </div>
      <table tabIndex={0} aria-label="Player values">
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">Player</th>
            <th scope="col" class="otdy-wide">
              Pos
            </th>
            <th scope="col" class="otdy-wide">
              Team
            </th>
            <th scope="col">Value</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((p) => (
            <tr key={p.playerId}>
              <td>{p.place}</td>
              <td>
                {p.name}
                <small class="otdy-sub">
                  {" "}
                  {p.position} {p.team ?? "FA"}
                </small>
              </td>
              <td class="otdy-wide">
                <span class="ot-pos" data-pos={p.position}>
                  {p.position}
                </span>
              </td>
              <td class="otdy-wide">{p.team ?? "FA"}</td>
              <td class="otdy-valcell">
                <span class="otdy-bar" aria-hidden="true">
                  <i style={{ width: `${Math.round((p.value / topValue) * 100)}%` }} />
                </span>
                {p.value.toFixed(0)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {shown.length === 0 ? <p class="ots-meaning">No player matches.</p> : null}
    </section>
  );
}

function PickTable(props: { readonly values: DynastyTradeValues }): JSX.Element {
  const { picks } = props.values;
  const value = (round: number, slot: number | null): string =>
    (picks.find((p) => p.round === round && p.slot === slot)?.value ?? 0).toFixed(0);
  return (
    <section class="ots-card" aria-labelledby="otdy-picks">
      <h2 id="otdy-picks" class="ots-head-kicker">
        Rookie pick values
      </h2>
      <p class="ots-meaning">
        What rookies taken at each pick of past rookie drafts really scored above a starter in their
        first three seasons ({props.values.teams}-team rounds). Rookie classes vary a lot from year
        to year, so read these as rough.
      </p>
      <table tabIndex={0} aria-label="Rookie pick values">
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
