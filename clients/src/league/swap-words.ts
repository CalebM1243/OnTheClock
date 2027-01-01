/** What the schedule table comes to, in a sentence or two. */
import { teamLabel, type TeamNames } from "./names";
import { schedulesFor, share, type Record3, type Swaps } from "./schedule-swap";

export function recordText({ wins, losses, ties }: Record3): string {
  return ties > 0 ? `${wins}-${losses}-${ties}` : `${wins}-${losses}`;
}

/** "Bears'", "Dogs'", "Team 3's". */
export const owned = (name: string): string => (name.endsWith("s") ? `${name}'` : `${name}'s`);

export interface Told {
  readonly first: string;
  readonly then: string | null;
}

function ofMine(swaps: Swaps, mine: number, names: TeamNames): Told | null {
  const real = swaps.records.get(mine)?.get(mine);
  const list = schedulesFor(swaps, mine);
  const best = list[0];
  const worst = list[list.length - 1];
  if (real === undefined || best === undefined || worst === undefined) return null;
  const were = recordText(real);
  const first =
    share(best.record) > share(real)
      ? `With ${owned(teamLabel(names, best.owner))} schedule you would be ${recordText(best.record)}, not ${were}.`
      : `No schedule would have given you better than your ${were}.`;
  const then =
    share(worst.record) < share(real)
      ? `Your worst would have been ${owned(teamLabel(names, worst.owner))}: ${recordText(worst.record)}.`
      : null;
  return { first, then };
}

/** With no team of your own: whoever would have gained the most. */
function ofAll(swaps: Swaps, names: TeamNames): Told {
  let found: { team: number; owner: number; gain: number } | null = null;
  for (const team of swaps.teams) {
    const real = swaps.records.get(team)?.get(team);
    const best = schedulesFor(swaps, team)[0];
    if (real === undefined || best === undefined) continue;
    const gain = share(best.record) - share(real);
    if (gain > (found?.gain ?? 0)) found = { team, owner: best.owner, gain };
  }
  if (found === null)
    return { first: "No team would have done better with another schedule.", then: null };
  const { team, owner } = found;
  const real = swaps.records.get(team)?.get(team) as Record3;
  const other = swaps.records.get(team)?.get(owner) as Record3;
  return {
    first: `${teamLabel(names, team)} would gain the most: ${recordText(other)} with ${owned(teamLabel(names, owner))} schedule, not ${recordText(real)}.`,
    then: null,
  };
}

export function swapFinding(swaps: Swaps, mine: number | null | undefined, names: TeamNames): Told {
  const own = typeof mine === "number" ? ofMine(swaps, mine, names) : null;
  return own ?? ofAll(swaps, names);
}
