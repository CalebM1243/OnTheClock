/**
 * What Lineup, Waivers and Trades offer once the season is over (#2819): the pages that
 * answer each tab's question from the season that was played. Only what this league has.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { dynastyLeague, knownNoMoves, usePlay } from "./kind";
import { meta, type MoreId } from "./more-meta";
import { benchLook, movesLook, type Look } from "./OffSeason";
import { OFF_SEASON_CSS } from "./off-season.styles";
import { mySeason, type MySeason } from "./off-season-facts";
import { PageRow } from "./PageRow";
import { readSeason } from "./season-read";
import { Figure } from "./TeamRow";
import { moreRows, type MoreGroup } from "./tabs";
import type { TabProps } from "./types";

export type ClosedTabId = "lineup" | "waivers" | "trade";

export interface ClosedRowsProps extends TabProps {
  readonly tab: ClosedTabId;
  readonly leagueId: string | null;
}

const ROWS: Readonly<Record<ClosedTabId, readonly MoreId[]>> = {
  lineup: ["regret", "whatif", "stars"],
  waivers: ["moves", "claims"],
  trade: ["moves", "whatif", "rivalries"],
};

type Item = MoreGroup["items"][number];

/** The team's own figures; `null` while they are read, or when the read failed. */
function useMine(props: ClosedRowsProps): MySeason | null {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [mine, setMine] = useState<MySeason | null>(null);
  useEffect(() => {
    if (leagueId === null) return undefined;
    let live = true;
    void readSeason(props, leagueId).then(({ odds, card }) => {
      if (!live) return;
      setMine(
        mySeason(odds.kind === "ok" ? odds.odds : null, card.kind === "ok" ? card.card : null),
      );
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId]);
  return mine;
}

/** The row as the off-season page words it, with its figure, where that page has one. */
function lookOf(item: Item, mine: MySeason | null, versus: boolean): Look {
  if (item.page === "regret" && mine !== null && mine.bench !== null) {
    return benchLook(mine.bench, versus);
  }
  if (item.page === "moves" && mine?.moves !== null && mine?.moves !== undefined)
    return movesLook(mine.moves);
  const name = item.page === "regret" ? "Left on your bench" : item.tab.label;
  return { id: item.page, icon: item.icon, name, about: item.about };
}

export function ClosedRows(props: ClosedRowsProps): JSX.Element {
  const { tab, platform, onOpenTab } = props;
  const play = usePlay(props);
  const mine = useMine(props);
  const had = moreRows(play, dynastyLeague(props), knownNoMoves(props)).flatMap((g) => g.items);
  const items = ROWS[tab]
    .filter((page) => page !== "claims" || platform === "sleeper")
    .flatMap((page) => had.filter((item) => item.page === page));
  return (
    <ul>
      {items.map((item) => {
        const look = lookOf(item, mine, play !== "guillotine");
        return (
          <PageRow
            key={item.page}
            icon={look.icon}
            name={look.name}
            about={look.about}
            onClick={() => onOpenTab?.(meta(item.page).id)}
            {...(look.figure === undefined
              ? {}
              : {
                  figure: (
                    <Figure under={look.figure.under} tone={look.figure.tone}>
                      {look.figure.text}
                    </Figure>
                  ),
                })}
          />
        );
      })}
    </ul>
  );
}

export const CLOSED_ROWS_CSS = OFF_SEASON_CSS;
