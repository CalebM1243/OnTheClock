/** The card "Since you last looked" (issue #2708): what changed for the players on the
 * person's list, on the Draft page and at the top of the Board. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { PlayerOpener, Tap } from "../player/Tap";
import type { BoardFetch } from "./load";
import { askSince, sayGotIt, type ChangedPlayerOut, type SinceOut } from "./since-load";
import { changeWords, countWords } from "./since-words";

export const FIRST_ROWS = 6;
const TWO_WEEKS_MS = 14 * 86_400_000;

export interface SinceLookedProps {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: BoardFetch;
  readonly now?: () => number;
  /** The page knows the person has a list, also one started since the card was read. */
  readonly listed?: boolean;
}

export const SINCE_CSS = `
.ot-since ul { list-style: none; margin: 0 0 var(--ot-space-2); padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ot-since li { display: flex; align-items: center; gap: var(--ot-space-3); min-width: 0; }
.ot-since li > span:last-child { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.ot-since-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-3); }
/* The Draft page paints a bare button in its form amber: these are never the next step. */
.otd-setup .ot-since-actions button { min-height: var(--ot-control); padding: 0 var(--ot-space-4); border: 1px solid var(--ot-line-strong); background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); font-weight: 600; }
`;

function useSince(props: SinceLookedProps) {
  const { fetch, serverUrl, token } = props;
  const [out, setOut] = useState<SinceOut | null>(null);
  useEffect(() => {
    let live = true;
    void askSince(fetch, serverUrl, token).then((got) => {
      if (live) setOut(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token]);
  const twoWeeks = async (): Promise<void> => {
    const now = props.now ?? Date.now;
    const from = new Date(now() - TWO_WEEKS_MS).toISOString().slice(0, 10);
    const got = await askSince(fetch, serverUrl, token, from);
    if (got !== null) setOut(got);
  };
  const gotIt = async (): Promise<void> => {
    const noted = await sayGotIt(fetch, serverUrl, token);
    if (!noted) return;
    // Ask again, so the card names the day it now counts from.
    const got = await askSince(fetch, serverUrl, token);
    setOut((was) => got ?? (was === null ? null : { ...was, players: [] }));
  };
  return { out, twoWeeks, gotIt };
}

export function SinceLooked(props: SinceLookedProps): JSX.Element | null {
  const { out, twoWeeks, gotIt } = useSince(props);
  const [every, setEvery] = useState(false);
  if (out === null || out.off) return null;
  const shown = every ? out.players : out.players.slice(0, FIRST_ROWS);
  return (
    <section class="ots-card ot-since" aria-labelledby="ot-since-title">
      <h2 id="ot-since-title">Since you last looked</h2>
      {!out.hasList && props.listed ? (
        <p>Changes for the players on your list will show here.</p>
      ) : !out.hasList ? (
        <p>
          Put players on your list and their changes show here.{" "}
          <a href="/app/this-or-that/">Make your list</a>
        </p>
      ) : (
        <>
          <p role="status">{countWords(out.players.length, out.since)}</p>
          {shown.length > 0 && <Rows players={shown} />}
          <div class="ot-since-actions">
            {out.players.length > FIRST_ROWS && !every && (
              <button type="button" class="ot-btn" onClick={() => setEvery(true)}>
                Show all
              </button>
            )}
            {out.players.length > 0 && (
              <button type="button" class="ot-btn" onClick={() => void gotIt()}>
                Got it
              </button>
            )}
            <button type="button" class="ot-btn" onClick={() => void twoWeeks()}>
              Show the last two weeks
            </button>
          </div>
        </>
      )}
    </section>
  );
}

function Rows({ players }: { readonly players: readonly ChangedPlayerOut[] }): JSX.Element {
  return (
    <PlayerOpener platform="sleeper">
      <ul>
        {players.map((player) => (
          <li key={player.playerId} class="ot-taps">
            <Tap
              player={{
                playerId: player.playerId,
                name: player.name,
                position: player.position ?? null,
                team: player.team ?? null,
              }}
            />
            <span>
              <strong>{player.name}</strong>
              <span>{changeWords(player)}</span>
            </span>
          </li>
        ))}
      </ul>
    </PlayerOpener>
  );
}
