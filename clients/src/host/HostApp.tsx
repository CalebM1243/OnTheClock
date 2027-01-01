/**
 * A draft held in one room (#2236): the host types each pick, and a second window shows
 * the board on the TV. No account; everything is kept in this browser.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { useHeadingOnNew } from "../site/AgainButton";
import { PageHeader } from "../site/PageHeader";
import { NO_CONNECTION, Problem } from "../site/Problem";
import { SiteFooter } from "../ui/SiteNav";
import { LazyAuctionRun, LazyAuctionTv } from "./auction-later";
import { type Held, isAuction } from "./keep";
import { keptPlayers, type Listed, loadPlayers, type PlayersFetch } from "./players";
import { type RunProps, RunView } from "./RunView";
import { SetupView } from "./SetupView";
import { TvView } from "./TvView";
import { useDraft } from "./use-draft";

export interface HostAppProps {
  readonly storage: TextStore;
  readonly fetch: PlayersFetch;
  /** This window is the TV's. */
  readonly tv: boolean;
  /** The server, for "Fill in from my league". */
  readonly door?: { readonly serverUrl: string; readonly fetch: LeagueFetch };
  /** Milliseconds since 1970 (tests pass a fixed clock). */
  readonly now?: () => number;
}

function usePlayers(props: HostAppProps, now: () => number) {
  const [players, setPlayers] = useState<readonly Listed[] | null>(() => {
    const kept = keptPlayers(props.storage).players;
    return kept.length > 0 ? kept : null;
  });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (props.tv) return;
    void loadPlayers(props.fetch, props.storage, now()).then(setPlayers);
  }, [attempt]);
  const again = (): void => {
    setPlayers(null);
    setAttempt((n) => n + 1);
  };
  return { players, again };
}

const SLEEPER_DOWN = "Sleeper isn't answering right now. Try again in a minute.";

/** The draft as it goes, snake or auction. */
function Running(props: Omit<RunProps, "draft"> & { readonly draft: Held }): JSX.Element {
  const { draft, ...rest } = props;
  if (!isAuction(draft)) return <RunView {...rest} draft={draft} />;
  return <LazyAuctionRun {...rest} auction={draft} />;
}

/** The TV's window. */
function Television(props: {
  readonly draft: Held | null;
  readonly now: () => number;
  readonly storage: TextStore;
}): JSX.Element {
  const { draft, now, storage } = props;
  if (draft !== null && isAuction(draft)) {
    return <LazyAuctionTv auction={draft} now={now} storage={storage} />;
  }
  return <TvView draft={draft} now={now} storage={storage} />;
}

export function HostApp(props: HostAppProps): JSX.Element {
  const now = props.now ?? Date.now;
  const { draft, saved, set } = useDraft(props.storage, props.tv);
  const { players, again } = usePlayers(props, now);
  // "Start the draft" and "End the draft" take their screen with them.
  useHeadingOnNew(draft === null);
  if (props.tv) return <Television {...props} draft={draft} now={now} />;
  return (
    <div class="ots-frame oth-frame">
      <PageHeader
        page={null}
        heading="Host a draft"
        help="host"
        line={draft === null ? "Type each pick in, and show the board on your TV." : undefined}
      />
      <div class="ots-page">
        {!saved && (
          <p role="alert">This browser isn't keeping the draft. Save a file before you close it.</p>
        )}
        {players !== null && players.length === 0 && (
          <>
            <Problem
              what="the player list"
              message={navigator.onLine ? SLEEPER_DOWN : NO_CONNECTION}
              onRetry={again}
            />
            <p>You can still add players by name.</p>
          </>
        )}
        {draft === null ? (
          <SetupView now={now} onStart={set} storage={props.storage} door={props.door} />
        ) : (
          <Running draft={draft} players={players ?? []} now={now} set={set} />
        )}
      </div>
      <SiteFooter />
    </div>
  );
}
