/**
 * The player view in a draft on the website (#1376): a tap on a drafted player shows what
 * the page holds of him, with no request. It closes when the person's turn starts.
 * The extension never imports this.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { RecentPickOut } from "../core/api.gen";
import { loadByes, type ByeList } from "../core/byes";
import { checkServerUrl } from "../core/server-url";
import type { TagsFetch } from "../core/tags";
import type { LikelyView, OnBlockView } from "../core/view";
import { browserTabHistory } from "../league/tab-history";
import { OverContext } from "../ui/back-closes";
import { ByesContext, TeamPlayersContext } from "../ui/MyTeam";
import { LikelyNameContext } from "../ui/words";
import { PlayerOpener, Tap, TapName, useLeavePlayer, type Fact, type TapPlayer } from "./Tap";

/** A pick of the practice board, as the view shows him. */
export function tappedPick(pick: RecentPickOut, teams: number): TapPlayer {
  const inRound = String(pick.pickNo - (pick.round - 1) * teams).padStart(2, "0");
  const who = pick.isYou ? "your team" : pick.team;
  return {
    playerId: pick.playerId ?? "",
    name: pick.name,
    position: pick.position,
    team: pick.nflTeam ?? null,
    facts: {
      tiles:
        pick.price === null
          ? [{ name: "Pick", value: `${pick.round}.${inRound}`, under: who }]
          : [{ name: "Paid", value: `$${pick.price}`, under: who }],
    },
  };
}

/** What the panel holds of the player up for bids. Not the high bid: the view keeps what it
 * opened with, and the next raise would make it wrong. */
function blockTiles(block: OnBlockView): readonly Fact[] {
  return [
    ...(block.bidUpTo === null ? [] : [{ name: "Bid up to", value: `$${block.bidUpTo}` }]),
    ...(block.likelyPrice === null
      ? []
      : [{ name: "Likely price", value: `$${block.likelyPrice}` }]),
  ];
}

/** The numbers the row he stands in already holds. */
function rowTiles(of: object): readonly Fact[] {
  const row = of as Partial<Record<"projectedPoints" | "adp" | "price" | "bidUpTo", number>>;
  return [
    ...(row.projectedPoints === undefined
      ? []
      : [{ name: "Projected", value: row.projectedPoints.toFixed(1), under: "points" }]),
    ...(row.adp === undefined ? [] : [{ name: "Usual pick", value: row.adp.toFixed(1) }]),
    ...(row.price === undefined ? [] : [{ name: "Likely price", value: `$${row.price}` }]),
    ...(row.bidUpTo === undefined ? [] : [{ name: "Bid up to", value: `$${row.bidUpTo}` }]),
  ];
}

/** The turn started under the view: the pick to take is where the person goes on. After a
 * moment, so it wins over the view handing focus back to what opened it. */
function toBestPick(): void {
  setTimeout(() => {
    const best = document.querySelector<HTMLElement>(".otc-lead");
    if (best === null) return;
    best.tabIndex = -1;
    best.focus({ preventScroll: true });
  }, 0);
}

function Team(props: { readonly children: ComponentChildren }): JSX.Element {
  const leave = useLeavePlayer();
  return (
    <TeamPlayersContext.Provider
      value={{
        myTurn: () => leave(toBestPick),
        name: (player) => <TapName player={player} />,
        face: (player, size, of) => (
          <Tap
            size={size}
            alone
            player={{ ...player, facts: { tiles: of === undefined ? [] : rowTiles(of) } }}
          />
        ),
        block: (block, name) => (
          <Tap
            size="l"
            player={{
              playerId: block.playerId,
              name,
              position: block.position,
              team: block.nflTeam,
              injury: block.injury?.tag ?? null,
              facts: { tiles: blockTiles(block) },
            }}
          />
        ),
        picture: (row) => (
          <Tap
            size="s"
            player={{
              playerId: row.playerId,
              name: row.name,
              position: row.position,
              team: row.nflTeam,
              facts: {
                tiles:
                  row.pick === null
                    ? []
                    : [
                        {
                          name: row.pick.startsWith("$") ? "Paid" : "Pick",
                          value: row.pick,
                          under: "your team",
                        },
                      ],
              },
            }}
          />
        ),
      }}
    >
      {props.children}
    </TeamPlayersContext.Provider>
  );
}

/** A likely pick's name in its chip: who he is is all the panel holds of him. */
function likelyName(one: LikelyView, words?: string): JSX.Element {
  const { playerId, name, position, nflTeam } = one;
  return (
    <TapName player={{ playerId, name, position, team: nflTeam, facts: { tiles: [] } }}>
      {words}
    </TapName>
  );
}

/** How the byes are asked for. */
export interface ByesFrom {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch?: unknown;
}

/** Read once as the draft opens; the panel never waits for it. */
function useByes(from: ByesFrom | undefined): ByeList | null {
  const [byes, setByes] = useState<ByeList | null>(null);
  useEffect(() => {
    if (from === undefined) return;
    const checked = checkServerUrl(from.serverUrl);
    if (!checked.ok) return;
    const get = (from.fetch ?? fetch) as TagsFetch;
    // Same origin only: a signed-in page's cookie goes with it, nowhere else.
    const ask: TagsFetch = (url, init) =>
      get(url, { ...init, credentials: "same-origin" } as typeof init);
    void loadByes(ask, checked.url, from.token).then(setByes);
  }, []);
  return byes;
}

export function DraftPlayers(props: {
  readonly byes?: ByesFrom;
  readonly place: "left" | "rail";
  readonly children: ComponentChildren;
}): JSX.Element {
  // "My team" and Find close on Back, as the player view does.
  const [over] = useState(() => browserTabHistory(window).over ?? null);
  const byes = useByes(props.byes);
  return (
    <OverContext.Provider value={over}>
      <PlayerOpener platform="sleeper" place={props.place} noPeek>
        <LikelyNameContext.Provider value={likelyName}>
          <ByesContext.Provider value={byes}>
            <Team>{props.children}</Team>
          </ByesContext.Provider>
        </LikelyNameContext.Provider>
      </PlayerOpener>
    </OverContext.Provider>
  );
}
