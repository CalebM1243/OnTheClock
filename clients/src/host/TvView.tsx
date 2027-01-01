/** The second window, for the TV: the board alone, who is up, and each new pick held up
 * large. Nothing on it can be pressed, and it gives no advice. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { keepScreenOn } from "../dashboard/wakelock";
import { Closing, RoundSummary, useAfterCard } from "../site/tv-round";
import { pickWords, TvSound } from "../site/tv-sound";
import { PlayerPic } from "../ui/PlayerPic";
import { Board } from "./Board";
import {
  clockWords,
  type Draft,
  onClock,
  ownerOf,
  pickLabel,
  type Recess,
  teamName,
} from "./model";
import { Up } from "./RunView";
import { Teams } from "./Teams";
import { dueKey, recapOf, startsOf, tvPick, doneRound } from "./tv-recap";
import { useTime } from "./use-draft";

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

/** The break's countdown, over the board so far. */
function Away(props: { readonly recess: Recess; readonly now: () => number }): JSX.Element {
  const time = useTime(props.now, true);
  const left = Math.max(0, props.recess.until - time);
  return (
    <div class="oth-away">
      <p>{left === 0 ? "Break's over" : "Break"}</p>
      <p class="oth-away-time" role="timer" aria-label="Break left">
        {clockWords({ endsAt: null, left }, time)}
      </p>
    </div>
  );
}

/** The round summary or closing screen, once the last card has gone. */
function Between({ draft, cardUp }: { readonly draft: Draft | null; readonly cardUp: boolean }) {
  const key = draft === null ? null : dueKey(draft);
  const due = useAfterCard(key, cardUp);
  // A break takes the screen from the summary.
  if (draft === null || !due || draft.recess) return null;
  if (key === "end") return <Closing teams={startsOf(draft)} />;
  const round = doneRound(draft);
  return round === null ? null : <RoundSummary recap={recapOf(draft, round)} />;
}

function said(draft: Draft | null, pickNo: number | null): string | null {
  if (draft === null || pickNo === null || draft.picks[pickNo] === undefined) return null;
  return pickWords(tvPick(draft, pickNo));
}

export function TvView(props: {
  readonly draft: Draft | null;
  readonly now: () => number;
  readonly storage: TextStore;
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
          // The pick clock waits out a break unseen: one countdown at a time.
          <Up
            draft={draft.recess ? { ...draft, clock: { endsAt: null, left: null } } : draft}
            now={now}
          />
        )}
        <TvSound storage={props.storage} said={said(draft, fresh)} />
        <button type="button" class="ot-btn" onClick={full}>
          Fill the screen
        </button>
      </div>
      {draft !== null &&
        (onClock(draft) === null ? <Teams draft={draft} /> : <Board draft={draft} />)}
      {draft?.recess ? <Away recess={draft.recess} now={now} /> : null}
      <Between draft={draft} cardUp={fresh !== null} />
      <div class="oth-tv-new" role="status">
        {draft === null || fresh === null ? null : (
          <Card key={fresh} draft={draft} pickNo={fresh} />
        )}
      </div>
    </div>
  );
}
