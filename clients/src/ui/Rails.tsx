/**
 * The columns beside the advice when the panel has a computer's whole page: who picks
 * before the person's turn, on the left. (The person's team, on the right, is in
 * `MyTeam.tsx`.) Phones, the extension and the practice page don't have them.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { OpponentRow, OpponentsView } from "../core/view";
import { LikelyChips } from "./words";

/** From these widths there is room for the team, and then for the other teams too. */
const TEAM_FROM = "(min-width: 1000px) and (min-height: 480px)";
const BOTH_FROM = "(min-width: 1280px) and (min-height: 480px)";

export type Rails = "none" | "team" | "both";

function fits(): Rails {
  if (typeof matchMedia !== "function") return "none";
  if (matchMedia(BOTH_FROM).matches) return "both";
  return matchMedia(TEAM_FROM).matches ? "team" : "none";
}

/** Which columns there is room for, now and as the window changes; none unless `wanted`. */
export function useRails(wanted: boolean): Rails {
  const [rails, setRails] = useState<Rails>(() => (wanted ? fits() : "none"));
  useEffect(() => {
    if (!wanted || typeof matchMedia !== "function") return undefined;
    const read = (): void => setRails(fits());
    const asked = [matchMedia(TEAM_FROM), matchMedia(BOTH_FROM)];
    for (const query of asked) query.addEventListener("change", read);
    read();
    return () => {
      for (const query of asked) query.removeEventListener("change", read);
    };
  }, [wanted]);
  return wanted ? rails : "none";
}

/** "3 teams pick before your next turn"; before the draft, "3 teams pick before you". */
export function beforeYou(teams: number, notStarted = false): string {
  const when = notStarted ? "before you" : "before your next turn";
  return teams === 1 ? `1 team picks ${when}` : `${teams} teams pick ${when}`;
}

function Team({
  row,
  opponents,
}: {
  readonly row: OpponentRow;
  readonly opponents: OpponentsView;
}) {
  const picks = opponents.upcoming.filter((pick) => pick.managerId === row.managerId);
  return (
    <li class="otc-turn" data-clock={String(row.onTheClock)}>
      <span class="otc-turn-top">
        <span class="otc-turn-name" title={row.name}>
          {row.name}
        </span>
        {row.budget === null ? <span class="otc-turn-pick num">{row.nextPick ?? ""}</span> : null}
      </span>
      <span class="otc-turn-sub num">
        {row.onTheClock ? <b>On the clock</b> : null}
        {row.budget ?? (/\d/.test(row.roster) ? `Has ${row.roster}` : row.roster)}
      </span>
      <LikelyChips likely={(picks[0]?.likely ?? row.likely).slice(0, 2)} />
    </li>
  );
}

/** The teams before the person's next turn, in order, each with who it will likely take;
 * in an auction, which has no order, every team with what it can still spend. */
export function TurnRail({ opponents }: { readonly opponents: OpponentsView }): JSX.Element {
  const before = opponents.rows.filter((row) => row.beforeMe || row.onTheClock);
  const after = opponents.rows.filter((row) => !(row.beforeMe || row.onTheClock));
  const auction = opponents.rows.some((row) => row.budget !== null);
  return (
    <aside class="otc-rail otc-rail-turns" aria-label="Other teams" tabIndex={0}>
      {before.length > 0 ? (
        <>
          <p class="otc-rail-title">{beforeYou(before.length, opponents.notStarted)}</p>
          <ol class="otc-turns">
            {before.map((row) => (
              <Team row={row} opponents={opponents} key={row.managerId} />
            ))}
          </ol>
        </>
      ) : null}
      {after.length > 0 ? (
        <>
          <p class="otc-rail-title">{auction ? "Other teams" : "After your next turn"}</p>
          <ol class="otc-turns" data-after={String(!auction)}>
            {after.map((row) => (
              <Team row={row} opponents={opponents} key={row.managerId} />
            ))}
          </ol>
        </>
      ) : null}
    </aside>
  );
}
