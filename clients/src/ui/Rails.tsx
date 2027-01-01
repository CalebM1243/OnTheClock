/**
 * The columns beside the advice when the panel has a computer's whole page: who picks
 * before the person's turn, on the left. (The person's team, on the right, is in
 * `MyTeam.tsx`.) Phones, the extension and the practice page don't have them. On a big
 * monitor a page with a draft board has the board on the left, those teams under it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { LikelyView, OpponentRow, OpponentsView } from "../core/view";
import { CanBid, MoneyLeft } from "./AuctionFloor";
import { Notes } from "./common";
import { percent } from "../core/format";
import { draftName } from "../core/short-name";
import { onPanelMoved, panelWindow } from "../core/panel-window";
import { Pic } from "./pics";
import { MateSaid } from "./mate-said";
import { LikelyName, Roster } from "./words";

/** From these widths there is room for the team, and then for the other teams too. */
const TEAM_FROM = "(min-width: 1000px) and (min-height: 480px)";
const BOTH_FROM = "(min-width: 1280px) and (min-height: 480px)";

/** And from these, for the whole draft board beside the advice. */
const BOARD_FROM = "(min-width: 1680px) and (min-height: 900px)";

export type Rails = "none" | "team" | "both" | "board";

function fits(): Rails {
  const at = panelWindow();
  if (typeof at.matchMedia !== "function") return "none";
  if (at.matchMedia(BOARD_FROM).matches) return "board";
  if (at.matchMedia(BOTH_FROM).matches) return "both";
  return at.matchMedia(TEAM_FROM).matches ? "team" : "none";
}

/** Tells of each change of what `fits` in the window the panel stands in. */
function watchWidth(read: () => void): () => void {
  const asked = [TEAM_FROM, BOTH_FROM, BOARD_FROM].map((query) => panelWindow().matchMedia(query));
  for (const query of asked) query.addEventListener("change", read);
  return () => {
    for (const query of asked) query.removeEventListener("change", read);
  };
}

/** Which columns there is room for, now and as the window changes (its width, or the panel
 * moved into another one); none unless `wanted`. */
export function useRails(wanted: boolean): Rails {
  const [rails, setRails] = useState<Rails>(() => (wanted ? fits() : "none"));
  useEffect(() => {
    if (!wanted || typeof matchMedia !== "function") return undefined;
    const read = (): void => setRails(fits());
    let unwatch = watchWidth(read);
    const forget = onPanelMoved(() => {
      unwatch();
      unwatch = watchWidth(read);
      read();
    });
    read();
    return () => {
      forget();
      unwatch();
    };
  }, [wanted]);
  return wanted ? rails : "none";
}

/** "3 teams pick before your next turn"; before the draft, "3 teams pick before you";
 * on the first of two turns in a row, "3 teams pick after your two picks". */
export function beforeYou(teams: number, notStarted = false, twice = false): string {
  let when = notStarted ? "before you" : "before your next turn";
  if (twice) when = "after your two picks";
  return teams === 1 ? `1 team picks ${when}` : `${teams} teams pick ${when}`;
}

/** The column's title, short enough for one line of it. */
function columnTitle(teams: number, opponents: OpponentsView): string {
  const words = beforeYou(teams, opponents.notStarted, opponents.onMyTurn === "twice");
  return opponents.notStarted ? words : words.replace(/ picks? (before your|after your)/, " $1");
}

/** The divider before the teams that pick later still. */
export function laterTeams(opponents: OpponentsView): string {
  return opponents.onMyTurn === "twice" ? "After that" : "After your next turn";
}

/** On the person's turn, what the likely picks suppose. */
export function AsIf({ opponents }: { readonly opponents: OpponentsView }) {
  return opponents.onMyTurn === undefined ? null : (
    <Notes notes={["Counted as if you take nobody they want."]} />
  );
}

/** Who a team will likely take, a row each: picture, short name, chance. With two picks
 * before the person's turn it is the likeliest at each, led by the pick, so that four such
 * teams fit a laptop's column. */
export function Likely({
  groups,
  most,
}: {
  /** How many names for each pick; else one where picks lead the rows, and two without. */
  readonly most?: number;
  readonly groups: readonly {
    readonly pick: string | null;
    readonly likely: readonly LikelyView[];
  }[];
}) {
  if (groups.every((group) => group.likely.length === 0)) return null;
  const led = groups.some((group) => group.pick !== null);
  const names = most ?? (led ? 1 : 2);
  return (
    <ul class="otc-turn-likely" data-led={String(led)} aria-label="Likeliest picks">
      {groups.flatMap((group) =>
        group.likely.slice(0, names).map((one, place) => (
          <li key={`${group.pick ?? ""}-${one.playerId}`}>
            {group.pick === null ? null : (
              <span class="otc-turn-at num">
                {place > 0 ? null : (
                  <>
                    <span class="otc-sr">At </span>
                    {group.pick}
                  </>
                )}
              </span>
            )}
            <Pic
              size="s"
              player={{
                playerId: one.playerId,
                name: one.name,
                position: one.position,
                team: one.nflTeam,
              }}
            />
            <span class="otc-turn-player" title={[one.name, one.position, one.nflTeam].join(" · ")}>
              <LikelyName one={one} words={draftName(one.name, one.position)} />
            </span>
            <b class="num">{percent(one.chance)}</b>
          </li>
        )),
      )}
    </ul>
  );
}

function Team({
  row,
  opponents,
}: {
  readonly row: OpponentRow;
  readonly opponents: OpponentsView;
}) {
  const picks = opponents.upcoming.filter((pick) => pick.managerId === row.managerId);
  const groups =
    picks.length === 0
      ? [{ pick: null, likely: row.likely }]
      : picks.map((one) => ({ pick: picks.length > 1 ? one.pick : null, likely: one.likely }));
  return (
    <li class="otc-turn" data-clock={String(row.onTheClock)} data-standing={row.money?.standing}>
      <span class="otc-turn-top">
        <span class="otc-turn-name" title={row.name}>
          {row.name}
        </span>
        {row.budget === null ? <span class="otc-turn-pick num">{row.nextPick ?? ""}</span> : null}
        {row.money ? <MoneyLeft money={row.money} /> : null}
      </span>
      <span class="otc-turn-sub num">
        {row.onTheClock ? <b>On the clock</b> : null}
        {row.money ? <CanBid money={row.money} /> : (row.budget ?? <Roster row={row} />)}
      </span>
      <MateSaid managerId={row.managerId} />
      <Likely groups={groups} />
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
          <p class="otc-rail-title">{columnTitle(before.length, opponents)}</p>
          <AsIf opponents={opponents} />
          <ol class="otc-turns">
            {before.map((row) => (
              <Team row={row} opponents={opponents} key={row.managerId} />
            ))}
          </ol>
        </>
      ) : null}
      {after.length > 0 ? (
        <>
          <p class="otc-rail-title">{auction ? "Other teams" : laterTeams(opponents)}</p>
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
