/**
 * "What if": what the season would have been without the league's trades. It says the
 * finding first, then each team's real record beside the one it would have had; any trade
 * can be switched back on. The server sends the games and each trade's weekly effect, so
 * toggling is instant.
 */
import type { JSX } from "preact";
import { Fragment } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { WhatIfOut } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { teamLabel, type TeamNames } from "./names";
import { More } from "./More";
import { nothingBut } from "./insights";
import { plural } from "./plural";
import { toneOf } from "./TeamRow";
import { finding, isOver, winsApart } from "./whatif-words";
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

function swing(value: number): string {
  return value > 0 ? `+${value}` : String(value);
}

/** The page opens on the season without any trade: what they changed is the question. */
export function WhatIf(props: {
  readonly whatif: WhatIfOut;
  readonly names?: Names;
  /** The person's own team, where the league says which it is. */
  readonly mine?: number | null | undefined;
}): JSX.Element {
  const { whatif, names } = props;
  const all = useMemo(() => new Set(whatif.trades.map((_, i) => i)), [whatif]);
  const [undone, setUndone] = useState<ReadonlySet<number>>(all);
  const real = useMemo(() => standings(whatif, new Set()), [whatif]);
  const now = useMemo(() => standings(whatif, undone), [whatif, undone]);
  const toggle = (index: number): void => {
    const next = new Set(undone);
    if (!next.delete(index)) next.add(index);
    setUndone(next);
  };
  const told = finding({ whatif, undone, now, real, names, mine: props.mine });
  return (
    <div class="otl-page" data-cols="">
      <section class="ots-card otl-leadcard otl-wide" aria-labelledby="otl-whatif-title">
        <h2 id="otl-whatif-title" data-page-heading>
          What if the trades never happened?
        </h2>
        <div role="status">
          <p class="otw-finding">{told.league}</p>
          {told.you !== null && <p class="otw-you">{told.you}</p>}
        </div>
      </section>
      <section class="ots-card" aria-labelledby="otl-whatif-table-title">
        <h2 id="otl-whatif-table-title">The standings, both ways</h2>
        <Standings whatif={whatif} names={names} now={now} real={real} />
        <HowItWorks whatif={whatif} />
      </section>
      <section class="ots-card otw-switches" aria-labelledby="otl-whatif-trades-title">
        <div class="otl-headline">
          <h2 id="otl-whatif-trades-title">Trades that count</h2>
          {all.size > 1 && (
            <button
              type="button"
              class="ot-btn"
              onClick={() => setUndone(undone.size === 0 ? all : new Set())}
            >
              {undone.size === 0 ? "Turn all off" : "Turn all on"}
            </button>
          )}
        </div>
        <TradeList whatif={whatif} names={names} undone={undone} onToggle={toggle} />
      </section>
    </div>
  );
}

function HowItWorks(props: { readonly whatif: WhatIfOut }): JSX.Element {
  const { whatif } = props;
  return (
    <More label="How this works">
      <p class="otl-note">
        Each week's score is the team's real score, plus or minus what the lineup its manager could
        have set would have scored without the trades you switch off (the same lineup rule as the
        trade grades). Regular season only
        {whatif.playoffTeams === null ? "" : `, top ${whatif.playoffTeams} make the playoffs`}.
        {whatif.median ? ` ${MEDIAN_NOTE}` : ""}
      </p>
      <p class="otl-note">
        {plural(whatif.games.length, "game")} replayed. A team's score without a trade uses its best
        lineup from the roster it would have had, so take this as an estimate of what would have
        happened.
        {hasApproximate(whatif)
          ? " For a team with more than five trades, switching several off at once adds their " +
            "effects one by one, so that combination is approximate."
          : ""}
      </p>
    </More>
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
    <ul class="otl-teams otl-whatif-trades">
      {whatif.trades.map((trade, index) => {
        const [a, b] = trade.sides as [
          WhatIfOut["trades"][number]["sides"][number],
          (typeof trade.sides)[number],
        ];
        const got = (side: typeof a): string => side.gets.join(", ") || nothingBut(trade);
        return (
          <li key={index}>
            <label class="otw-trade">
              <input
                type="checkbox"
                checked={!undone.has(index)}
                onChange={() => props.onToggle(index)}
              />
              <span class="otl-team-words">
                <strong class="otl-team-name">
                  Week {trade.week}: {label(names, a.team)} and {label(names, b.team)}
                </strong>
                <span class="otw-got">
                  {label(names, a.team)} got {got(a)}; {label(names, b.team)} got {got(b)}
                </span>
                <span class="otl-team-sub">{impactText(names, impacts[index])}</span>
              </span>
            </label>
          </li>
        );
      })}
    </ul>
  );
}

/** The table as it would stand, each team's real record beside it. */
function Standings(props: {
  readonly whatif: WhatIfOut;
  readonly names: Names;
  readonly now: readonly Standing[];
  readonly real: readonly Standing[];
}): JSX.Element {
  const { whatif, names, now, real } = props;
  const byTeam = new Map<number, Standing>(real.map((s) => [s.team, s]));
  return (
    <table class="otw-table">
      <thead>
        <tr>
          <th scope="col" colSpan={2}>
            Team
          </th>
          <th scope="col">As it was</th>
          <th scope="col">Without</th>
        </tr>
      </thead>
      <tbody>
        {now.map((row, i) => {
          const firstOut = !row.playoffs && now[i - 1]?.playoffs === true;
          return (
            <Fragment key={row.team}>
              {firstOut && (
                <tr class="otw-line">
                  <td colSpan={4}>
                    {isOver(whatif) ? "Missed the playoffs" : "Out of the playoffs"}
                  </td>
                </tr>
              )}
              <TeamLine row={row} was={byTeam.get(row.team) ?? row} names={names} />
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

function TeamLine(props: {
  readonly row: Standing;
  readonly was: Standing;
  readonly names: Names;
}): JSX.Element {
  const { row, was, names } = props;
  const name = label(names, row.team);
  const diff = winsApart(row, was);
  const moved = row.playoffs === was.playoffs ? "" : row.playoffs ? "in" : "out";
  const words = [
    diff === 0 ? "" : `${swing(diff)} ${Math.abs(diff) === 1 ? "win" : "wins"}`,
    moved === "" ? "" : moved === "in" ? "into the playoffs" : "out of the playoffs",
  ].filter(Boolean);
  return (
    <tr data-changed={words.length > 0 ? "" : undefined}>
      <td class="otw-place">{row.rank}</td>
      <th scope="row">
        <span class="otw-team">
          <TeamDisc team={row.team} name={name} size="s" />
          <span class="otl-team-words">
            <span class="otl-team-name">{name}</span>
            {words.length > 0 && <span class="otl-team-sub">{words.join(", ")}</span>}
          </span>
        </span>
      </th>
      <td class="otw-was">{record(was)}</td>
      <td class="otw-now" data-tone={diff === 0 ? undefined : toneOf(diff)}>
        {record(row)}
      </td>
    </tr>
  );
}
