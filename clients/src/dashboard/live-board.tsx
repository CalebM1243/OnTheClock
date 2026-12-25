/**
 * The live draft page's Board tab and its "Just taken" line. The website only: the draft
 * room the extension sits on has a board of its own. The grid is loaded when the tab is
 * first opened.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DraftPick, DraftSnapshot, Manager } from "../core/api.gen";
import { teamChoices } from "../core/view";
import type { PanelBoard } from "../ui/Panel";

/** How many of the latest picks the line names. */
const TAKEN = 3;

function teamName(manager: Manager | undefined, slot: number): string {
  return manager?.teamName || manager?.displayName || `Team ${slot}`;
}

/** "Just taken: Saquon Barkley (RB) · CeeDee Lamb (WR)", newest first; in an auction
 * "Just taken: Saquon Barkley $41 to Sam's Team". "" before the first pick, and null when
 * no draft is under way. */
export function justTaken(snapshot: DraftSnapshot): string | null {
  if (snapshot.status !== "drafting" && snapshot.status !== "paused") return null;
  const auction = snapshot.context.settings.draftType === "auction";
  const latest = snapshot.picks
    .filter((pick) => !pick.isKeeper)
    .sort((a, b) => b.pickNo - a.pickNo)
    .slice(0, TAKEN);
  if (latest.length === 0) return "";
  const one = (pick: DraftPick): string =>
    auction && pick.auctionAmount !== null
      ? `${pick.player.name} $${pick.auctionAmount} to ${teamName(pick.manager, pick.draftSlot)}`
      : `${pick.player.name} (${pick.player.position ?? "?"})`;
  return `Just taken: ${latest.map(one).join(" · ")}`;
}

type Grid = typeof import("./LiveGrid").LiveGrid;

function LazyGrid(props: {
  readonly snapshot: DraftSnapshot;
  readonly slot: number | null;
}): JSX.Element {
  const [grid, setGrid] = useState<{ readonly Grid: Grid } | "failed" | null>(null);
  useEffect(() => {
    let live = true;
    import("./LiveGrid").then(
      (loaded) => {
        if (live) setGrid({ Grid: loaded.LiveGrid });
      },
      () => {
        if (live) setGrid("failed");
      },
    );
    return () => {
      live = false;
    };
  }, []);
  if (grid === null) return <p class="otc-empty">Opening the board…</p>;
  if (grid === "failed") {
    return <p class="otc-empty">The board didn't load. Reload the page to try again.</p>;
  }
  return <grid.Grid snapshot={props.snapshot} slot={props.slot} />;
}

/** What the panel needs for its Board tab, from the draft as it stands. */
export function liveBoard(snapshot: DraftSnapshot, slot: number | null): PanelBoard {
  const mine = teamChoices(snapshot).some((team) => team.slot === slot) ? slot : null;
  return {
    taken: justTaken(snapshot),
    body: () => <LazyGrid snapshot={snapshot} slot={mine} />,
  };
}
