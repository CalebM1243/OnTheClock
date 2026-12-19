/**
 * The chart itself: every player on the dynasty list with his value (filtered by name
 * and position), and the rookie picks' values by round.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { DynastyValuedPlayer, DynastyTradeValues } from "../core/api.gen";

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

export function ValueTables(props: { readonly values: DynastyTradeValues }): JSX.Element {
  return (
    <div class="ots-two">
      <PlayerTable players={props.values.players} />
      <PickTable values={props.values} />
    </div>
  );
}

function PlayerTable(props: { readonly players: readonly DynastyValuedPlayer[] }): JSX.Element {
  const [text, setText] = useState("");
  const [position, setPosition] = useState<string>("All");
  const shown = filterPlayers(props.players, text, position);
  return (
    <section class="ots-card" aria-labelledby="otdy-players">
      <h2 id="otdy-players">Player values</h2>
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
            <th scope="col">Pos</th>
            <th scope="col">Team</th>
            <th scope="col">Value</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((p) => (
            <tr key={p.playerId}>
              <td>{p.place}</td>
              <td>{p.name}</td>
              <td>{p.position}</td>
              <td>{p.team ?? "FA"}</td>
              <td>{p.value.toFixed(0)}</td>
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
      <h2 id="otdy-picks">Rookie pick values</h2>
      <p class="ots-meaning">
        What rookies taken at each pick of past rookie drafts really scored above a starter in their
        first three seasons ({props.values.teams}-team rounds). Rookie classes vary a lot from year
        to year, so read these as rough.
      </p>
      <table tabIndex={0} aria-label="Rookie pick values">
        <thead>
          <tr>
            <th scope="col">Round</th>
            <th scope="col">Unknown pick</th>
            {SLOTS_SHOWN.map((s) => (
              <th key={s} scope="col">
                Pick {s}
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
