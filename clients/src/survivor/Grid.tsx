/** The season's chances, a club a row and a week a column. Tap a cell to use that club in
 * that week. */
import type { JSX } from "preact";

import type { ClubChancesOut, WinCellOut } from "../core/api.gen";
import { logoUrl } from "../ui/PlayerPic";
import type { Picks } from "./plan";
import { against, cellLabel, percent } from "./words";

/** How strongly a cell is shaded: none at even chances, most at a sure thing. */
const shade = (chance: number): string => `${Math.round(Math.max(0, chance - 0.5) * 50)}%`;

function Cell(props: {
  readonly team: string;
  readonly cell: WinCellOut;
  readonly picks: Picks;
  readonly onPick: (week: number, team: string) => void;
}): JSX.Element {
  const { team, cell, picks, onPick } = props;
  const picked = picks.get(cell.week) === team;
  const used = !picked && [...picks.values()].includes(team);
  const state = picked ? "picked" : used ? "used" : null;
  return (
    <td>
      <button
        type="button"
        class="onv-cell"
        style={{ "--onv-shade": shade(cell.chance) }}
        data-state={state ?? undefined}
        aria-pressed={picked}
        aria-label={cellLabel(team, cell, state)}
        onClick={() => onPick(cell.week, team)}
      >
        <span>{against(cell)}</span>
        <b>{percent(cell.chance)}</b>
      </button>
    </td>
  );
}

/** A logo that didn't come leaves its room, not a broken picture. */
function hide(event: Event): void {
  (event.currentTarget as HTMLImageElement).style.visibility = "hidden";
}

function ClubRow(props: {
  readonly club: ClubChancesOut;
  readonly weeks: readonly number[];
  readonly picks: Picks;
  readonly onPick: (week: number, team: string) => void;
}): JSX.Element {
  const { club, weeks, picks, onPick } = props;
  const used = [...picks.values()].includes(club.team);
  const byWeek = new Map(club.weeks.map((cell) => [cell.week, cell]));
  return (
    <tr>
      <th scope="row" data-used={used || undefined}>
        <img alt="" width="20" height="20" loading="lazy" onError={hide} src={logoUrl(club.team)} />
        {club.team}
      </th>
      {weeks.map((week) => {
        const cell = byWeek.get(week);
        return cell === undefined ? (
          <td key={week} class="onv-off">
            Bye
          </td>
        ) : (
          <Cell key={week} team={club.team} cell={cell} picks={picks} onPick={onPick} />
        );
      })}
    </tr>
  );
}

export function Grid(props: {
  readonly clubs: readonly ClubChancesOut[];
  readonly weeks: readonly number[];
  readonly now: number;
  readonly picks: Picks;
  readonly onPick: (week: number, team: string) => void;
}): JSX.Element {
  return (
    // Focusable, so the keyboard can scroll it.
    <div class="onv-scroll" role="region" aria-label="Win chances by week" tabIndex={0}>
      <table class="onv-grid">
        <thead>
          <tr>
            <th scope="col">Club</th>
            {props.weeks.map((week) => (
              <th key={week} scope="col" data-now={week === props.now || undefined}>
                Wk {week}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {props.clubs.map((club) => (
            <ClubRow key={club.team} club={club} {...props} />
          ))}
        </tbody>
      </table>
    </div>
  );
}
