/**
 * "What if" standings on the trades page: each team's record with every trade (the
 * real one), with none, or with any trades switched off one by one. The server sends
 * the games and each trade's weekly effect, so toggling is instant.
 */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { WhatIfOut } from "../core/api.gen";
import { teamLabel, type TeamNames } from "./names";
import {
  hasApproximate,
  MEDIAN_NOTE,
  record,
  standings,
  tradeImpact,
  type Standing,
  type TradeImpact,
} from "./whatif-standings";

type Names = TeamNames;

const label = teamLabel;

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function swing(value: number): string {
  return value > 0 ? `+${value}` : String(value);
}

export function WhatIf(props: { readonly whatif: WhatIfOut; readonly names?: Names }): JSX.Element {
  const { whatif, names } = props;
  const [undone, setUndone] = useState<ReadonlySet<number>>(new Set());
  const real = useMemo(() => standings(whatif, new Set()), [whatif]);
  const now = useMemo(() => standings(whatif, undone), [whatif, undone]);
  const toggle = (index: number): void => {
    const next = new Set(undone);
    if (!next.delete(index)) next.add(index);
    setUndone(next);
  };
  const all = whatif.trades.map((_, i) => i);
  return (
    <section class="ots-card" aria-labelledby="otl-whatif-title">
      <h2 id="otl-whatif-title">What if the trades never happened?</h2>
      <p class="otl-note">
        Each week's score is the team's real score, plus or minus what the lineup its manager could
        have set would have scored without the trades you switch off (the same lineup rule as the
        trade grades). Regular season only
        {whatif.playoffTeams === null ? "" : `, top ${whatif.playoffTeams} make the playoffs`}.
        {whatif.median ? ` ${MEDIAN_NOTE}` : ""}
      </p>
      <div class="otl-platforms" role="group" aria-label="Trades to count">
        <button type="button" aria-pressed={undone.size === 0} onClick={() => setUndone(new Set())}>
          All trades (real)
        </button>
        <button
          type="button"
          aria-pressed={undone.size === all.length}
          onClick={() => setUndone(new Set(all))}
        >
          No trades
        </button>
      </div>
      <TradeList whatif={whatif} names={names} undone={undone} onToggle={toggle} />
      <StandingsTable whatif={whatif} names={names} now={now} real={real} />
      <p class="otl-note">
        {plural(whatif.games.length, "game")} replayed. A team's score without a trade uses its best
        lineup from the roster it would have had, so this estimates rather than reproduces what
        would have happened.
        {hasApproximate(whatif)
          ? " For a team with more than five trades, switching several off at once adds their " +
            "effects one by one, so that combination is approximate."
          : ""}
      </p>
    </section>
  );
}

function impactText(names: Names, impact: TradeImpact | undefined): string {
  if (impact === undefined || (impact.changed.length === 0 && impact.playoffs.length === 0)) {
    return "Changed no results.";
  }
  const parts = impact.playoffs.map(
    (p) => `${label(names, p.team)} ${p.madeIt ? "makes" : "misses"} the playoffs because of it.`,
  );
  if (impact.changed.length > 0) {
    const who = impact.changed.map((c) => `${label(names, c.team)} (${swing(c.wins)})`);
    parts.unshift(`Changed wins for ${who.join(", ")}.`);
  }
  return parts.join(" ");
}

function TradeList(props: {
  readonly whatif: WhatIfOut;
  readonly names: Names;
  readonly undone: ReadonlySet<number>;
  readonly onToggle: (index: number) => void;
}): JSX.Element {
  const { whatif, names, undone } = props;
  const impacts = useMemo(
    () => whatif.trades.map((_, index) => tradeImpact(whatif, index)),
    [whatif],
  );
  return (
    <ul class="otl-moves otl-whatif-trades">
      {whatif.trades.map((trade, index) => {
        const [a, b] = trade.sides as [
          WhatIfOut["trades"][number]["sides"][number],
          (typeof trade.sides)[number],
        ];
        const got = (side: typeof a): string => side.gets.join(", ") || "nothing";
        return (
          <li key={index} class="otl-move">
            <label class="otw-trade">
              <input
                type="checkbox"
                checked={!undone.has(index)}
                onChange={() => props.onToggle(index)}
              />
              <strong>
                Week {trade.week}: {label(names, a.team)} and {label(names, b.team)}
              </strong>
            </label>
            <span class="otl-why">
              {label(names, a.team)} got {got(a)}; {label(names, b.team)} got {got(b)}
            </span>
            <span class="otl-whatif-impact otl-why">{impactText(names, impacts[index])}</span>
          </li>
        );
      })}
    </ul>
  );
}

function StandingsTable(props: {
  readonly whatif: WhatIfOut;
  readonly names: Names;
  readonly now: readonly Standing[];
  readonly real: readonly Standing[];
}): JSX.Element {
  const { whatif, names, now, real } = props;
  const byTeam = new Map<number, Standing>(real.map((s) => [s.team, s]));
  return (
    <table class="otl-table">
      <thead>
        <tr>
          <th scope="col">Team</th>
          <th scope="col">Record</th>
          <th scope="col">Real</th>
          <th scope="col">Wins vs real</th>
          <th scope="col">Playoffs</th>
        </tr>
      </thead>
      <tbody>
        {now.map((row) => {
          const was = byTeam.get(row.team);
          const diff = was === undefined ? 0 : row.wins + row.ties / 2 - (was.wins + was.ties / 2);
          const moved = was !== undefined && was.playoffs !== row.playoffs;
          return (
            <tr key={row.team}>
              <td>
                {row.rank}. {label(names, row.team)}
              </td>
              <td class="num">{record(row)}</td>
              <td class="num">{was === undefined ? "" : record(was)}</td>
              <td class="num">{diff === 0 ? "" : swing(diff)}</td>
              <td>
                {row.playoffs ? "In" : whatif.playoffTeams === null ? "" : "Out"}
                {moved ? (row.playoffs ? " (was out)" : " (was in)") : ""}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
