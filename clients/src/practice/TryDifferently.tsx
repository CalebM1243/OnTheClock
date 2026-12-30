/** After a snake draft: go back to any of the person's picks and draft on from there, and,
 * at the end of that draft, how it came out against the one it left. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { ordinal } from "../core/ordinal";
import type { TextStore } from "../dashboard/remembered";
import { Pic } from "../ui/pics";
import {
  practiceAgain,
  type Client,
  type PracticePick,
  type PracticeSettings,
  type PracticeState,
} from "./load";
import { loadLast, saveLast, type PastDraft, type PastPlayer } from "./past-list";
import { Position } from "./Position";
import { StartProblem } from "./Setup";

const OTHERS = "The other teams pick again too.";
export const NOT_KEPT = "This draft is no longer kept.";

export function TryDifferently(props: {
  readonly api: Client;
  readonly draftId: string;
  readonly teams: number;
  readonly mine: readonly PracticePick[];
  /** How many of the players "Finish for me" took. */
  readonly helped: number;
  readonly settings: PracticeSettings | null;
  readonly storage: TextStore;
  readonly onStarted: (draft: PracticeState, settings?: PracticeSettings) => void;
}): JSX.Element | null {
  const { api } = props;
  // A kept player's pick was never a turn to choose at, nor one made for the person before
  // the round the draft started in.
  const from = props.settings?.startRound ?? 1;
  const mine = props.mine.filter((p) => !p.kept && p.round >= from);
  const [busy, setBusy] = useState<PracticePick | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [handOpen, setHandOpen] = useState(false);
  const [gone, setGone] = useState(false);
  const [last, setLast] = useState<PracticePick | null>(null);
  const start = async (pick: PracticePick): Promise<void> => {
    setBusy(pick);
    setLast(pick);
    setProblem(null);
    const answer = await practiceAgain(api, props.draftId, pick.pickNo);
    setBusy(null);
    if (!answer.ok) {
      if (answer.status === 404) setGone(true);
      else setProblem(answer.message);
      setHandOpen(answer.status === 409);
      return;
    }
    props.onStarted(answer.value, props.settings ?? undefined);
    const made = loadLast(props.storage, answer.value.draftId);
    if (made === null) return;
    // "Finish for me" takes the last picks of a draft: those before this one stay counted.
    const before = mine.indexOf(pick);
    saveLast(props.storage, {
      ...made,
      helped: Math.max(0, before - (mine.length - props.helped)),
      again: { draftId: props.draftId, round: pick.round, pickNo: pick.pickNo },
    });
  };
  if (mine.length === 0) return null;
  if (gone) {
    return (
      <p class="otp-note otp-differently" role="status">
        {NOT_KEPT}
      </p>
    );
  }
  return (
    <details class="otp-differently">
      <summary>Try it differently</summary>
      <p class="otp-note">Pick a turn and draft on from there. {OTHERS}</p>
      <ol aria-label="Your picks">
        {mine.map((pick) => (
          <li key={pick.pickNo}>
            <button type="button" disabled={busy !== null} onClick={() => void start(pick)}>
              <span class="otp-no">Round {pick.round}</span>
              <span class="otp-past-name">
                <Pic size="s" player={faceOf(pick)} />
                {pick.name} <Position position={pick.position} />
              </span>
            </button>
          </li>
        ))}
      </ol>
      <StartProblem
        api={api}
        problem={problem}
        handOpen={handOpen}
        onEnded={() => {
          if (last !== null) void start(last);
        }}
        onNo={() => setProblem(null)}
      />
    </details>
  );
}

const keyOf = (p: PastPlayer): string => p.playerId ?? p.name;

/** The players of `team` the other one doesn't have. */
function only(team: readonly PastPlayer[], other: readonly PastPlayer[]): string[] {
  const there = new Set(other.map(keyOf));
  return team.filter((p) => !there.has(keyOf(p))).map((p) => p.name);
}

/** This draft beside the one it was started from; nothing for any other draft, or once that
 * one is off the list. */
export function SinceThen(props: {
  readonly result: PastDraft;
  readonly past: readonly PastDraft[];
}): JSX.Element | null {
  const { result } = props;
  const { again } = result;
  if (again === undefined) return null;
  const before = props.past.find((d) => d.draftId === again.draftId);
  if (before === undefined) return null;
  const grade =
    before.grade === result.grade
      ? `grade ${result.grade} both times`
      : `grade ${before.grade} to ${result.grade}`;
  const place =
    before.rank === result.rank
      ? `${ordinal(result.rank)} of ${result.teams} both times`
      : `${ordinal(before.rank)} to ${ordinal(result.rank)} of ${result.teams}`;
  const got = only(result.team, before.team);
  const lost = only(before.team, result.team);
  return (
    <div class="otp-since">
      <p>
        From round {again.round}: {grade}, {place}.
      </p>
      {got.length === 0 ? (
        <p>You ended with the same players.</p>
      ) : (
        <>
          <p>New on your team: {got.join(", ")}.</p>
          <p>Gone from it: {lost.join(", ")}.</p>
        </>
      )}
      <p class="otp-note">{OTHERS}</p>
    </div>
  );
}

/** A pick of the person's, as his picture wants him. */
function faceOf(pick: PracticePick) {
  return {
    playerId: pick.playerId ?? "",
    name: pick.name,
    position: pick.position,
    team: pick.nflTeam,
  };
}
