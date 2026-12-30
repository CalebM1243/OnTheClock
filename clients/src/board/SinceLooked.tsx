/** The card "Since you last looked" (issue #2708): what changed for the players on the
 * person's list, on the Draft page and at the top of the Board. */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import { PlayerOpener, Tap } from "../player/Tap";
import type { BoardFetch } from "./load";
import type { ChangedPlayerOut } from "./since-load";
import { changeWords, countWords } from "./since-words";
import { useSince, type Since } from "./use-since";

export const FIRST_ROWS = 6;

export interface SinceLookedProps {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: BoardFetch;
  readonly now?: () => number;
  /** The page knows the person has a list, also one started since the card was read. */
  readonly listed?: boolean;
  /** The Draft page before a draft: no card until it has a change to show (#3197). */
  readonly onlyNews?: boolean | undefined;
}

export const SINCE_CSS = `
.ot-since ul { list-style: none; margin: 0 0 var(--ot-space-2); padding: 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ot-since li { display: flex; align-items: center; gap: var(--ot-space-3); min-width: 0; }
.ot-since li > span:last-child { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.ot-since-actions { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-3); }
/* The Draft page paints a bare button in its form amber: these are never the next step. */
.otd-setup .ot-since-actions button { min-height: var(--ot-control); padding: 0 var(--ot-space-4); border: 1px solid var(--ot-line-strong); background: var(--ot-btn); box-shadow: var(--ot-btn-shadow); color: var(--ot-text); font-weight: 600; }
`;

export function SinceLooked(props: SinceLookedProps): JSX.Element | null {
  return <SinceCard since={useSince(props)} listed={props.listed} onlyNews={props.onlyNews} />;
}

/** Whether a card that shows only news has none yet. Once shown it stays, so "Got it"
 * leaves its line. */
function useQuiet(out: Since["out"], onlyNews: boolean | undefined): boolean {
  const had = useRef(false);
  had.current ||= (out?.players.length ?? 0) > 0;
  return out?.off === true || (onlyNews === true && !had.current);
}

/** The card, drawn from a read its page has made. */
export function SinceCard(props: {
  readonly since: Since;
  readonly listed?: boolean | undefined;
  /** How many players stand there before "Show all". */
  readonly first?: number;
  /** The Board's top leaves looking further back to My notes. */
  readonly short?: boolean;
  readonly onlyNews?: boolean | undefined;
}): JSX.Element | null {
  const { out, twoWeeks, gotIt } = props.since;
  const first = props.first ?? FIRST_ROWS;
  const [every, setEvery] = useState(false);
  const said = useRef<HTMLParagraphElement>(null);
  const read = async (): Promise<void> => {
    await gotIt();
    // The button is gone with the changes: a keyboard goes on from the line that says so.
    setTimeout(() => {
      if (document.activeElement === document.body) said.current?.focus();
    });
  };
  const quiet = useQuiet(out, props.onlyNews);
  if (out === null || quiet) return null;
  const shown = every ? out.players : out.players.slice(0, first);
  return (
    <section
      class={`ots-card ot-since${props.short === true ? " ot-since-line" : ""}`}
      aria-labelledby="ot-since-title"
    >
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
          <p role="status" ref={said} tabIndex={-1}>
            {countWords(out.players.length, out.since)}
          </p>
          {shown.length > 0 && <Rows players={shown} />}
          <div class="ot-since-actions">
            {out.players.length > first && !every && (
              <button type="button" class="ot-btn" onClick={() => setEvery(true)}>
                Show all
              </button>
            )}
            {out.players.length > 0 && (
              <button type="button" class="ot-btn" onClick={() => void read()}>
                Got it
              </button>
            )}
            {props.short !== true && (
              <button type="button" class="ot-btn" onClick={() => void twoWeeks()}>
                Show the last two weeks
              </button>
            )}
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
