/** "Your call" in the player view (#3111): how many games he will miss, how good he is when
 * he plays, and what that makes of his number. The person's own opinion, said as one. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { Call, OwnCalls } from "../core/api.gen";
import { Icon } from "../site/Icon";
import {
  GAMES,
  HOW_GOOD,
  NO_CALL,
  callWords,
  calledPoints,
  listedOf,
  placeWith,
  sameCall,
  type Called,
} from "./calls";
import { loadCalls, saveCall, type CallServer } from "./load";

/** A press waits this long for the next one before it is saved. */
export const SAVE_AFTER_MS = 500;

export interface YourCallProps {
  readonly playerId: string;
  /** The list he stands in, as it is now. */
  readonly players: readonly Called[];
  readonly server: CallServer;
  /** A call was saved: the page's numbers are to be read again. */
  readonly onSaved: () => void;
}

const callOf = (all: OwnCalls | null, playerId: string): Call =>
  all?.calls.find((c) => c.playerId === playerId)?.call ?? NO_CALL;

/** What is saved, what is on the screen, and the way from one to the other. */
function useCall(props: YourCallProps) {
  const { playerId } = props;
  const [all, setAll] = useState<OwnCalls | null>(null);
  const [draft, setDraft] = useState<Call | null>(null);
  const [problem, setProblem] = useState("");
  const now = useRef(props);
  now.current = props;
  const waiting = useRef<{ call: Call; timer: ReturnType<typeof setTimeout> } | null>(null);
  const live = useRef(true);

  const save = async (): Promise<void> => {
    if (waiting.current === null) return;
    const { call, timer } = waiting.current;
    clearTimeout(timer);
    waiting.current = null;
    const answer = await saveCall(now.current.server, playerId, call);
    if (answer.kind === "ok") now.current.onSaved();
    if (!live.current) return;
    setProblem(answer.kind === "ok" ? "" : `Your call didn't save. ${answer.message}`);
    if (answer.kind === "ok") setAll(answer.value);
    // A press made meanwhile stands; else what is saved does.
    if (waiting.current === null) setDraft(null);
  };
  const change = (call: Call): void => {
    if (waiting.current !== null) clearTimeout(waiting.current.timer);
    waiting.current = { call, timer: setTimeout(() => void save(), SAVE_AFTER_MS) };
    setDraft(call);
  };
  const read = async (): Promise<void> => {
    const answer = await loadCalls(now.current.server);
    if (!live.current) return;
    if (answer.kind === "ok") setAll(answer.value);
    setProblem(answer.kind === "ok" ? "" : `Your calls couldn't be read. ${answer.message}`);
  };
  useEffect(() => {
    live.current = true;
    void read();
    return () => {
      live.current = false;
      void save(); // closed right after a press
    };
  }, []);
  return { all, call: draft ?? callOf(all, playerId), change, problem, read };
}

function Games(props: { readonly call: Call; readonly onChange: (call: Call) => void }) {
  const { call, onChange } = props;
  const step = (by: number): void => onChange({ ...call, misses: call.misses + by });
  return (
    <div class="otcl-games" role="group" aria-labelledby="otcl-games">
      <span id="otcl-games">Games he'll miss</span>
      <span class="otcl-step">
        <button
          type="button"
          aria-label="One game fewer"
          disabled={call.misses <= 0}
          onClick={() => step(-1)}
        >
          <Icon name="minus" />
        </button>
        <output aria-live="polite">{call.misses}</output>
        <button
          type="button"
          aria-label="One game more"
          disabled={call.misses >= GAMES}
          onClick={() => step(1)}
        >
          <Icon name="plus" />
        </button>
      </span>
    </div>
  );
}

function HowGood(props: { readonly call: Call; readonly onChange: (call: Call) => void }) {
  const { call, onChange } = props;
  return (
    <fieldset class="otcl-good">
      <legend>When he plays</legend>
      <div>
        {HOW_GOOD.map(({ id, name }) => (
          <label key={id}>
            <input
              type="radio"
              name="otcl-good"
              checked={call.better === id}
              onChange={() => onChange({ ...call, better: id })}
            />
            {name}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Both numbers with his place at his position. */
function Numbers(props: {
  readonly him: Called;
  readonly players: readonly Called[];
  readonly call: Call;
}): JSX.Element {
  const { him, players, call } = props;
  const listed = listedOf(him);
  const yours = calledPoints(listed, call);
  const said = (name: string, points: number, place: string): JSX.Element => (
    <div>
      <dt>{name}</dt>
      <dd>
        <strong>{points.toFixed(0)}</strong> points, {place}
      </dd>
    </div>
  );
  return (
    <dl class="otcl-numbers">
      {said("Listed", listed, placeWith(players, him, listed, listedOf))}
      {said(
        "Yours",
        yours,
        placeWith(players, him, yours, (p) => p.points),
      )}
    </dl>
  );
}

function Closed({ all }: { readonly all: OwnCalls }): JSX.Element {
  return (
    <p>
      The {all.season} season has started, so calls are closed. They open again in October, for the
      next one.
    </p>
  );
}

function Making(props: {
  readonly him: Called;
  readonly players: readonly Called[];
  readonly all: OwnCalls;
  readonly call: Call;
  readonly onChange: (call: Call) => void;
}): JSX.Element {
  const { him, all, call, onChange } = props;
  const saved = callOf(all, him.playerId);
  if (all.calls.length >= all.most && sameCall(saved, NO_CALL))
    return <p>You have a call on {all.most} players, which is the most. Put one back first.</p>;
  return (
    <>
      <Games call={call} onChange={onChange} />
      <HowGood call={call} onChange={onChange} />
      <Numbers him={him} players={props.players} call={call} />
      {(him.injury ?? null) !== null && (
        <p>His listed number may already count some of his injury.</p>
      )}
      <p class="otcl-small">
        Your opinion, not our forecast. It counts on your Board and cheat sheet, not in draft
        advice, and only you see it.
      </p>
      {!sameCall(call, NO_CALL) && (
        <button type="button" class="ot-btn" onClick={() => onChange(NO_CALL)}>
          Put back
        </button>
      )}
    </>
  );
}

export function YourCall(props: YourCallProps): JSX.Element | null {
  const { players, playerId } = props;
  const { all, call, change, problem, read } = useCall(props);
  const him = players.find((p) => p.playerId === playerId);
  const [open, setOpen] = useState(him?.call !== undefined);
  if (him === undefined) return null;
  return (
    <details class="otcl" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>
        Your call <small>{callWords(call) || "As listed"}</small>
      </summary>
      <div class="otcl-body">
        {problem !== "" && (
          <p class="otcl-problem" role="alert">
            {problem}
          </p>
        )}
        {all === null && problem === "" && <p role="status">Reading your calls…</p>}
        {all === null && problem !== "" && (
          <button type="button" class="ot-btn" onClick={() => void read()}>
            Try again
          </button>
        )}
        {all !== null && !all.open && <Closed all={all} />}
        {all !== null && all.open && (
          <Making him={him} players={players} all={all} call={call} onChange={change} />
        )}
      </div>
    </details>
  );
}
