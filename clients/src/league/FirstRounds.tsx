/**
 * The card before a draft: the first six rounds played out many times from the person's
 * spot (issue #2379). Nothing is asked for until "Play it out" is pressed.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { BoardFetch } from "../board/load";
import { FillButton } from "../board/plan/FillButton";
import { fromRows, type Found } from "../board/plan/fill";
import { MAX_ROUNDS } from "../board/plan/model";
import type { FirstRoundsOut, TookOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import type { Client } from "../practice/load";
import {
  askFirstRounds,
  GIVE_UP_MS,
  pauseAfter,
  pressed,
  rows,
  settingsFor,
  stopFirstRounds,
  type Asked,
  type Choice,
  type Row,
} from "./first-rounds";

/** `played`: what there is to show, which before the end is the drafts that are in. */
type Phase =
  | { readonly kind: "idle"; readonly played?: FirstRoundsOut | undefined }
  | {
      readonly kind: "working";
      readonly done: number;
      readonly total: number;
      readonly played?: FirstRoundsOut | undefined;
    }
  | { readonly kind: "done"; readonly played: FirstRoundsOut }
  | {
      readonly kind: "failed";
      readonly message: string;
      readonly played?: FirstRoundsOut | undefined;
    };

const TOO_LONG =
  "This is taking longer than usual. The drafts are still being played: try again in a few minutes.";

/** Asks until the drafts are played, with growing pauses, and stops after five minutes. */
async function play(
  client: Client,
  asked: Asked,
  tell: (phase: Phase) => void,
  wait: (ms: number) => Promise<boolean>,
  live: () => boolean,
): Promise<void> {
  const ready = await settingsFor(client, asked);
  // Dropped while the league was read: nothing may be started.
  if (!live()) return;
  if (!ready.ok) return void tell({ kind: "failed", message: ready.message });
  let waited = 0;
  let played: FirstRoundsOut | undefined;
  for (let asks = 0; waited <= GIVE_UP_MS; asks += 1) {
    const answer = await askFirstRounds(client, ready.settings);
    if (!answer.ok) return void tell({ kind: "failed", message: answer.message, played });
    const { state, done, total, message } = answer.value;
    if (state === "done") return void tell({ kind: "done", played: answer.value });
    if (state === "failed") {
      const why = message ?? "That didn't work. Try again.";
      return void tell({ kind: "failed", message: why, played });
    }
    // The server sends none until a few are in.
    if (answer.value.runs.length > 0) played = answer.value;
    tell({ kind: "working", done, total, played });
    const pause = pauseAfter(asks);
    waited += pause;
    if (!(await wait(pause))) return;
  }
  tell({ kind: "failed", message: TOO_LONG, played });
}

/** The work of one press, dropped when the card goes. A stop is told to the server only
 * once the ask in flight has ended, so that ask can't start the work again after it; and
 * the next press waits for the stop. */
export function usePlay(client: Client, asked: Asked) {
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  const gone = useRef<(() => void) | null>(null);
  const turn = useRef<Promise<unknown>>(Promise.resolve());
  useEffect(() => () => gone.current?.(), []);
  /** `keep`: go on showing the drafts that are in. */
  const stop = (keep: boolean): void => {
    if (gone.current === null) return;
    gone.current();
    gone.current = null;
    setPhase((was) => ({ kind: "idle", played: keep ? was.played : undefined }));
    turn.current = turn.current.then(() => stopFirstRounds(client));
  };
  const start = (): void => {
    gone.current?.();
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let woken: ((go: boolean) => void) | undefined;
    gone.current = () => {
      live = false;
      clearTimeout(timer);
      woken?.(false);
    };
    const wait = (ms: number): Promise<boolean> =>
      new Promise((resolve) => {
        if (!live) return void resolve(false);
        woken = resolve;
        timer = setTimeout(() => resolve(true), ms);
      });
    setPhase({ kind: "working", done: 0, total: 0 });
    const tell = (next: Phase): void => {
      if (live) setPhase(next);
    };
    turn.current = turn.current.then(() =>
      live ? play(client, asked, tell, wait, () => live) : undefined,
    );
  };
  return { phase, start, stop };
}

/** The spot to draft from, asked of the person while the league has set no order. */
function Spot(props: {
  readonly teams: number;
  readonly spot: number;
  readonly onPick: (spot: number) => void;
}): JSX.Element {
  return (
    <label class="otl-first-spot">
      Your draft spot
      <select
        value={String(props.spot)}
        onChange={(event) => props.onPick(Number(event.currentTarget.value))}
      >
        <option value="0">Choose one</option>
        {Array.from({ length: props.teams }, (_, i) => (
          <option key={i} value={String(i + 1)}>
            {i + 1}
          </option>
        ))}
      </select>
    </label>
  );
}

/** A man Sleeper's list holds, as the player view asks for him. */
const tapped = (player: TookOut) => ({
  playerId: player.playerId,
  name: player.name,
  position: player.position,
  team: player.nflTeam,
  injury: null,
  bySleeperId: true,
});

function RoundRow(props: {
  readonly row: Row;
  readonly chosen: readonly Choice[];
  readonly onPress: (choice: Choice) => void;
}): JSX.Element {
  const { row, chosen } = props;
  return (
    <li>
      <h3>Round {row.round}</h3>
      <ul>
        {row.top.map(({ player, times }) => (
          <li key={player.playerId} class="ot-taps">
            <Tap
              player={tapped(player)}
              pic={<PlayerPic source="sleeper" player={{ ...player, team: player.nflTeam }} />}
            />
            <button
              type="button"
              class="otl-first-pick"
              aria-pressed={chosen.some(
                (c) => c.round === row.round && c.playerId === player.playerId,
              )}
              onClick={() => props.onPress({ round: row.round, playerId: player.playerId })}
            >
              <span>{player.name}</span>{" "}
              <span class="otl-first-times">
                {times} of {row.of}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </li>
  );
}

const when = (played: string): string =>
  new Date(played).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });

/** "Use as my plan": the three of each round, into the league's plan. */
function UsePlan(props: {
  readonly plan: PlanFor;
  readonly found: () => readonly Found[];
}): JSX.Element {
  const { client, asked } = props.plan;
  const server = {
    fetch: client.fetch as BoardFetch,
    serverUrl: client.baseUrl,
    token: client.token,
  };
  const league = `${asked.platform}:${asked.leagueId}`;
  return (
    <FillButton
      server={server}
      label="Use as my plan"
      fill={() => ({ league, found: props.found(), count: MAX_ROUNDS, spot: asked.spot })}
    />
  );
}

interface PlanFor {
  readonly client: Client;
  readonly asked: Asked;
}

function Played({
  played,
  plan,
}: {
  readonly played: FirstRoundsOut;
  /** `null` while more drafts are coming in. */
  readonly plan: PlanFor | null;
}): JSX.Element {
  const [chosen, setChosen] = useState<readonly Choice[]>([]);
  return (
    <>
      <p class="otl-note">Press a name to see only the drafts where you took him.</p>
      {chosen.length === 0 ? null : (
        <button type="button" class="ot-btn" onClick={() => setChosen([])}>
          Show all {played.runs.length} drafts
        </button>
      )}
      <ol class="otl-first-rounds">
        {rows(played.runs, played.rounds, chosen).map((row) => (
          <RoundRow
            key={row.round}
            row={row}
            chosen={chosen}
            onPress={(choice) => setChosen(pressed(chosen, choice))}
          />
        ))}
      </ol>
      {plan === null ? null : (
        <UsePlan
          plan={plan}
          found={() => fromRows(rows(played.runs, played.rounds, chosen), chosen)}
        />
      )}
      <p class="otl-note">
        {played.state === "done"
          ? `Played ${played.total} times${played.playedAt ? ` on ${when(played.playedAt)}` : ""}`
          : `From the first ${played.runs.length} of ${played.total} drafts`}{" "}
        against computer drafters. Your leaguemates will differ.
      </p>
      {(played.leftOut ?? []).map((note) => (
        <p key={note} class="otl-note">
          {note}
        </p>
      ))}
    </>
  );
}

export function FirstRounds(props: {
  readonly client: Client;
  readonly asked: Asked;
}): JSX.Element {
  const [chosen, setChosen] = useState(0);
  const spot = props.asked.spot > 0 ? props.asked.spot : chosen;
  const { phase, start, stop } = usePlay(props.client, { ...props.asked, spot });
  return (
    <section class="ots-card otl-first" aria-labelledby="otl-first-title">
      <h2 id="otl-first-title">Your first six rounds</h2>
      {phase.kind === "idle" && (
        <p>We can draft them many times from your spot and show who you end up with.</p>
      )}
      {props.asked.spot > 0 ? null : (
        <Spot
          teams={props.asked.teams}
          spot={chosen}
          onPick={(next) => {
            stop(false);
            setChosen(next);
          }}
        />
      )}
      {phase.kind === "working" && (
        <>
          <p role="status">
            Playing it out
            {phase.total > 0 ? `: ${phase.done} of ${phase.total} drafts` : "…"}
          </p>
          {phase.total > 0 && (
            <progress value={phase.done} max={phase.total} aria-label="Drafts played" />
          )}
          <p class="otl-note">
            {phase.played === undefined
              ? "The first ones show soon, and it waits while a live draft is on."
              : "The numbers change as more come in."}
          </p>
          <button type="button" class="ot-btn" onClick={() => stop(true)}>
            Stop
          </button>
        </>
      )}
      {phase.kind === "failed" && <p role="alert">{phase.message}</p>}
      {phase.played !== undefined && (
        <Played
          played={phase.played}
          plan={
            phase.kind === "working"
              ? null
              : { client: props.client, asked: { ...props.asked, spot } }
          }
        />
      )}
      {(phase.kind === "idle" || phase.kind === "failed") && (
        <button type="button" class="ot-btn" disabled={spot === 0} onClick={start}>
          {phase.kind === "failed" ? "Try again" : "Play it out"}
        </button>
      )}
    </section>
  );
}
