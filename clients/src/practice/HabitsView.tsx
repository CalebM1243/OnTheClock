/** "Your practice drafts so far" once it is opened (issue #2066): the players you keep
 * taking, how you start and what each draft spot gave you. Loaded at that first opening. */
import type { JSX } from "preact";
import { useLayoutEffect, useRef, useState } from "preact/hooks";

import { Tap } from "../player/Tap";
import { ENOUGH, habitsOf, kindsOf, type Habits, type SpotResults, type Taken } from "./habits";
import type { PastDraft } from "./past-list";
import { Position } from "./Position";

const SHOWN = 8;

export function HabitsBody({ past }: { readonly past: readonly PastDraft[] }): JSX.Element {
  const kinds = kindsOf(past);
  const [chosen, setChosen] = useState<string | null>(null);
  const kind = kinds.some((k) => k.kind === chosen) ? (chosen ?? "") : (kinds[0]?.kind ?? "");
  const habits = habitsOf(past, kind);
  return (
    <div class="otp-habits-body">
      {kinds.length > 1 && (
        <label class="otp-habits-kind">
          Drafts with
          <select value={kind} onChange={(e) => setChosen(e.currentTarget.value)}>
            {kinds.map((k) => (
              <option key={k.kind} value={k.kind}>
                {k.label}
              </option>
            ))}
          </select>
        </label>
      )}
      <Said key={kind} habits={habits} kind={kind} />
    </div>
  );
}

const times = (n: number): string => (n === 1 ? "1 more time" : `${n} more times`);

const leftOutWords = ({ leftOut, leftOutPart }: Habits): string =>
  `${leftOut === 1 ? "1 draft is" : `${leftOut} drafts are`} left out: ${
    leftOutPart
      ? 'started at a later round, or "Finish for me" took much of the team'
      : '"Finish for me" took more than a third of the team'
  }.`;

function Said(props: { readonly habits: Habits; readonly kind: string }): JSX.Element {
  const { habits, kind } = props;
  const league = kind.startsWith("sleeper:") || kind.startsWith("espn:");
  const leftOut = habits.leftOut > 0 && <p class="otp-note">{leftOutWords(habits)}</p>;
  if (habits.drafts < ENOUGH) {
    return (
      <>
        <p>
          Practice {times(ENOUGH - habits.drafts)} with {league ? "this league" : "these settings"}{" "}
          to see your habits.
        </p>
        {leftOut}
      </>
    );
  }
  return (
    <>
      <p class="otp-note">
        Your own {habits.drafts} drafts. The other teams here are ours, so this shows what you do,
        not what will happen in your real draft.
      </p>
      {leftOut}
      <Keep players={habits.players} drafts={habits.drafts} />
      <Starting habits={habits} />
      {habits.spots.length > 0 && <Spots spots={habits.spots} />}
    </>
  );
}

const range = (t: Taken): string => (t.from === t.to ? t.from : `${t.from} to ${t.to}`);

function Keep(props: { readonly players: readonly Taken[]; readonly drafts: number }): JSX.Element {
  const { players, drafts } = props;
  const [all, setAll] = useState(false);
  const list = useRef<HTMLOListElement>(null);
  // "Show all" goes: focus is on the first player it brought.
  useLayoutEffect(() => {
    if (all) (list.current?.children[SHOWN] as HTMLElement | undefined)?.focus();
  }, [all]);
  return (
    <>
      <h3>Players you keep taking</h3>
      {players.length === 0 ? (
        <p class="otp-note">You haven't taken any player twice.</p>
      ) : (
        <ol class="otp-habits-players" ref={list}>
          {(all ? players : players.slice(0, SHOWN)).map((t) => (
            <Player key={t.key} taken={t} drafts={drafts} />
          ))}
        </ol>
      )}
      {!all && players.length > SHOWN && (
        <button type="button" class="otp-habits-all" onClick={() => setAll(true)}>
          Show all {players.length}
        </button>
      )}
    </>
  );
}

function Player(props: { readonly taken: Taken; readonly drafts: number }): JSX.Element {
  const { taken, drafts } = props;
  const p = taken.player;
  const share = `${taken.count} of ${drafts}`;
  return (
    <li class="ot-taps" tabIndex={-1}>
      <Tap
        size="s"
        player={{
          playerId: p.playerId ?? "",
          name: p.name,
          position: p.position,
          team: p.nflTeam,
          facts: { tiles: [{ name: "Taken", value: share, under: range(taken) }] },
        }}
      />
      <span class="otp-past-name">
        {p.name} <Position position={p.position} />
        <small>{range(taken)}</small>
      </span>
      <span class="otp-habits-share">{share}</span>
    </li>
  );
}

function Starting({ habits }: { readonly habits: Habits }): JSX.Element {
  const { starts, drafts, auction } = habits;
  return (
    <>
      <h3>How you start</h3>
      <p class="otp-note">{auction ? "Your three biggest buys." : "Your first three rounds."}</p>
      {starts.length === 0 ? (
        <p>No two drafts started the same way.</p>
      ) : (
        <ul class="otp-habits-starts">
          {starts.map((s) => (
            <li key={s.positions}>
              <strong>{s.positions}</strong> in {s.count} of {drafts}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

const odds = (share: number | null): string =>
  share === null ? "no odds" : `${Math.round(share * 100)}%`;

function Spots({ spots }: { readonly spots: readonly SpotResults[] }): JSX.Element {
  return (
    <>
      <h3>By draft spot</h3>
      <p class="otp-note">Newest first. Grades swing with luck.</p>
      <dl class="otp-habits-spots">
        {spots.map(({ slot, results }) => (
          <div key={slot}>
            <dt>Spot {slot}</dt>
            <dd>
              Grade {results.map((r) => r.grade).join(", ")}
              <small>Playoffs {results.map((r) => odds(r.playoffs)).join(", ")}</small>
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}
