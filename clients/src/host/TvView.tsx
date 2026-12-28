/** The second window, for the TV: the board alone, who is up, and each new pick held up
 * large. Nothing on it can be pressed, and it gives no advice. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { keepScreenOn } from "../dashboard/wakelock";
import { PlayerPic } from "../ui/PlayerPic";
import { Board } from "./Board";
import { type Draft, onClock, ownerOf, pickLabel, teamName } from "./model";
import { Up } from "./RunView";
import { Teams } from "./Teams";

export const CARD_MS = 5_000;

/** The pick entered since the window was last drawn, for a few seconds. */
function useNewPick(draft: Draft | null): number | null {
  const [shown, setShown] = useState<number | null>(null);
  const seen = useRef<readonly number[] | null>(null);
  useEffect(() => {
    const before = seen.current;
    const log = draft?.log ?? [];
    seen.current = log;
    const last = log.at(-1);
    if (before !== null && last !== undefined && !before.includes(last)) setShown(last);
    else if (shown !== null && !log.includes(shown)) setShown(null);
  }, [draft]);
  useEffect(() => {
    if (shown === null) return undefined;
    const timer = setTimeout(() => setShown(null), CARD_MS);
    return () => clearTimeout(timer);
  }, [shown]);
  return shown;
}

function Card({ draft, pickNo }: { readonly draft: Draft; readonly pickNo: number }) {
  const entry = draft.picks[pickNo];
  if (entry === undefined) return null;
  const { id, name, position, team } = entry.player;
  return (
    <div class="oth-card">
      <PlayerPic player={{ playerId: id, name, position, team }} source="sleeper" size="l" />
      <p class="oth-card-name">{name}</p>
      <p>{[position, team].filter(Boolean).join(" · ")}</p>
      <p>{`${teamName(draft.setup, ownerOf(draft, pickNo))} · pick ${pickLabel(draft.setup, pickNo)}`}</p>
    </div>
  );
}

export function TvView(props: {
  readonly draft: Draft | null;
  readonly now: () => number;
}): JSX.Element {
  const { draft, now } = props;
  const fresh = useNewPick(draft);
  useEffect(() => keepScreenOn(), []);
  // A long draft is taller than the screen: the pick on the clock stays in sight.
  useEffect(() => {
    document.querySelector(".oth-tv [data-now]")?.scrollIntoView?.({ block: "center" });
  }, [draft]);
  const full = (): void => {
    void document.documentElement.requestFullscreen?.().catch(() => undefined);
  };
  return (
    <div class="oth-tv">
      <div class="oth-tv-top">
        {draft === null ? (
          <h1>Start the draft in the other window</h1>
        ) : (
          <Up draft={draft} now={now} />
        )}
        <button type="button" class="ot-btn" onClick={full}>
          Fill the screen
        </button>
      </div>
      {draft !== null &&
        (onClock(draft) === null ? <Teams draft={draft} /> : <Board draft={draft} />)}
      <div class="oth-tv-new" role="status">
        {draft === null || fresh === null ? null : (
          <Card key={fresh} draft={draft} pickNo={fresh} />
        )}
      </div>
    </div>
  );
}
