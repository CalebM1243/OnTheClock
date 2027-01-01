/** One player of the person's choice, and the pick he went at each Monday. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { MondayDraftOut, PlayerWeek } from "../core/api.gen";
import type { Client } from "../practice/load";
import { readMonday, type League } from "./load";
import { atPick, choices, dayOf, nameOf, teamsIn } from "./model";

/** The least picks the line's height stands for, so a move of one or two looks small. */
const LEAST_SPAN = 24;

/** The line's points, oldest first: the earlier he goes, the higher. */
export function linePoints(weeks: readonly PlayerWeek[]): readonly (readonly [number, number])[] {
  const asc = [...weeks].reverse();
  const picks = asc.flatMap(({ pick }) => (pick === null ? [] : [pick.pickNo]));
  const best = Math.min(...picks);
  const span = Math.max(Math.max(...picks) - best, LEAST_SPAN);
  const step = 100 / Math.max(asc.length - 1, 1);
  return asc.flatMap(({ pick }, i) =>
    pick === null ? [] : ([[i * step, ((pick.pickNo - best) / span) * 100]] as const),
  );
}

export function Weekly(props: {
  readonly client: Client;
  readonly league: League;
  readonly draft: MondayDraftOut;
}): JSX.Element {
  const { client, league, draft } = props;
  const [player, setPlayer] = useState("");
  const [weeks, setWeeks] = useState<readonly PlayerWeek[] | null>(null);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    setWeeks(null);
    setProblem("");
    if (player === "") return undefined;
    let live = true;
    void readMonday(client, league, { player }).then((answer) => {
      if (!live) return;
      if (answer.ok) setWeeks(answer.value.player);
      else setProblem("We couldn't read his weeks. Try again in a minute.");
    });
    return () => {
      live = false;
    };
  }, [player]);
  return (
    <section class="ots-card" aria-labelledby="omo-weekly">
      <h2 id="omo-weekly">One player, week by week</h2>
      <label class="omo-choose">
        Player
        <select value={player} onChange={(e) => setPlayer(e.currentTarget.value)}>
          <option value="">Choose one</option>
          {choices(draft).map(([group, picks]) => (
            <optgroup key={group} label={group}>
              {picks.map((p) => (
                <option key={p.playerId} value={p.playerId}>
                  {p.name}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>
      <p role="status">{problem}</p>
      {weeks !== null && <Line weeks={weeks} draft={draft} />}
    </section>
  );
}

function Line(props: {
  readonly weeks: readonly PlayerWeek[];
  readonly draft: MondayDraftOut;
}): JSX.Element {
  const { weeks, draft } = props;
  const points = linePoints(weeks);
  return (
    <>
      {points.length > 1 && (
        <svg class="omo-line" viewBox="-3 -8 106 116" preserveAspectRatio="none" aria-hidden="true">
          <polyline points={points.map((p) => p.join(",")).join(" ")} />
        </svg>
      )}
      <ul class="omo-each">
        {weeks.map(({ week, pick }) => (
          <li key={week}>
            <span>{dayOf(week)}</span>
            <strong>{pick === null ? "Not drafted" : atPick(pick, teamsIn(draft))}</strong>
            <span>{pick === null ? "" : nameOf(draft, pick.team)}</span>
          </li>
        ))}
      </ul>
    </>
  );
}
