/**
 * The player view in a draft on the website (#1376): a tap on a drafted player shows what
 * the page holds of him, with no request. It closes when the person's turn starts.
 * The extension never imports this.
 */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import type { RecentPickOut } from "../core/api.gen";
import type { OnBlockView } from "../core/view";
import { browserTabHistory } from "../league/tab-history";
import { OverContext } from "../ui/back-closes";
import { TeamPlayersContext } from "../ui/MyTeam";
import { PlayerOpener, Tap, useLeavePlayer, type Fact, type TapPlayer } from "./Tap";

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

function Team(props: { readonly children: ComponentChildren }): JSX.Element {
  const leave = useLeavePlayer();
  return (
    <TeamPlayersContext.Provider
      value={{
        myTurn: leave,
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

export function DraftPlayers(props: {
  readonly place: "left" | "rail";
  readonly children: ComponentChildren;
}): JSX.Element {
  // "My team" and Find close on Back, as the player view does.
  const [over] = useState(() => browserTabHistory(window).over ?? null);
  return (
    <OverContext.Provider value={over}>
      <PlayerOpener platform="sleeper" place={props.place}>
        <Team>{props.children}</Team>
      </PlayerOpener>
    </OverContext.Provider>
  );
}
