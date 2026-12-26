/** Lineup, Waivers and Trades after the league's season: one sentence on when
 * they open, and the way to the page that has something now. */
import type { JSX } from "preact";

import { Empty } from "../site/Empty";
import { toKickoff } from "./kickoff";
import { OFF_SEASON, SEASON_OVER, useOffSeason } from "./off-season";
import type { TabProps } from "./types";

const OPENS: Readonly<Record<string, string>> = {
  lineup: "Lineups open",
  waivers: "Waivers open",
  trade: "Trades open",
};

export function ClosedTab(
  props: TabProps & { readonly tab: string; readonly message: string },
): JSX.Element {
  const { message, tab, onOpenTab } = props;
  useOffSeason(props);
  const opens = OPENS[tab] ?? "This page opens";
  const go = `Go to ${OFF_SEASON}`;
  const home = onOpenTab === undefined ? null : { label: go, onClick: () => onOpenTab("week") };
  return (
    <Empty
      heading={SEASON_OVER}
      headingId="otl-draft-title"
      {...(home === null ? {} : { action: home })}
    >
      <span>{message === SEASON_OVER ? `${opens} again with week 1.` : message}</span>{" "}
      {toKickoff(props.now())}.
    </Empty>
  );
}
