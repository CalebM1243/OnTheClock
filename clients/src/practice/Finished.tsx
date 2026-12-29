/** The end of a practice draft: how it went against the ones before, and the next one a
 * tap away, from the same spot or another. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { AuctionOut } from "../core/api.gen";
import { BoardButton } from "../share/BoardButton";
import type { BoardData } from "../share/board-data";
import {
  startPractice,
  type Client,
  type PracticePick,
  type PracticeSettings,
  type PracticeState,
} from "./load";
import { NextRow } from "./next";
import { SinceThen, TryDifferently } from "./TryDifferently";
import { Agreed, GradeTile, PastChart } from "./Past";
import { againstPlan, type Against } from "./planned";
import { compared, gradesBySpot, helpedWords, type PastDraft } from "./past-list";
import { useEndHeading } from "./place";
import { StartProblem } from "./Setup";
import { NO_SPOT, SpotChoice } from "./Spot";

/** Starts the next draft with the settings of the last one. */
function Again(props: {
  readonly api: Client;
  /** Teams in the draft just finished, and whether it was an auction (no spots there). */
  readonly teams: number;
  readonly auction: boolean;
  readonly settings: PracticeSettings;
  readonly grades: ReadonlyMap<number, string>;
  readonly onStarted: (draft: PracticeState, settings: PracticeSettings) => void;
}): JSX.Element {
  const { api, settings } = props;
  const [slot, setSlot] = useState(settings.slot ?? NO_SPOT);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [handOpen, setHandOpen] = useState(false);
  const free = !props.auction;
  const inLeague = Boolean(settings.sleeperLeague ?? settings.espnLeague);
  const start = async (): Promise<void> => {
    setBusy(true);
    setProblem(null);
    const next = free ? { ...settings, slot: slot === NO_SPOT ? null : slot } : settings;
    const answer = await startPractice(api, next);
    setBusy(false);
    if (answer.ok) props.onStarted(answer.value, next);
    else {
      setProblem(answer.message);
      setHandOpen(answer.status === 409);
    }
  };
  return (
    <form
      class="otp-again"
      onSubmit={(event) => {
        event.preventDefault();
        if (!busy) void start();
      }}
    >
      {free ? (
        <SpotChoice
          teams={props.teams}
          value={slot}
          grades={props.grades}
          inLeague={inLeague}
          onChange={setSlot}
        />
      ) : null}
      <button type="submit" disabled={busy}>
        {busy ? "The other teams are drafting…" : "Draft again"}
      </button>
      <StartProblem
        api={api}
        problem={problem}
        handOpen={handOpen}
        onEnded={() => void start()}
        onNo={() => setHandOpen(false)}
      />
    </form>
  );
}

/** Where an auction's money went: by position, most first, and what was never spent. */
export function Spent(props: {
  readonly auction: AuctionOut;
  readonly mine: readonly PracticePick[];
  /** The money plan beside what was paid; null without a plan. */
  readonly against?: readonly Against[] | null;
}): JSX.Element {
  const { budget, budgetLeft } = props.auction;
  const byPosition = new Map<string, number>();
  for (const { position, price } of props.mine) {
    if (price === null) continue;
    byPosition.set(position ?? "?", (byPosition.get(position ?? "?") ?? 0) + price);
  }
  const parts = [...byPosition].sort((a, b) => b[1] - a[1]);
  return (
    <section class="otp-spent" aria-labelledby="otp-spent-title">
      <h3 id="otp-spent-title">
        You spent ${budget - budgetLeft} of ${budget}
      </h3>
      <div class="otp-spent-bar" aria-hidden="true">
        {parts.map(([position, dollars]) => (
          <i key={position} class="ot-hue" data-pos={position} style={{ flexGrow: dollars }} />
        ))}
        {budgetLeft > 0 ? <i data-left style={{ flexGrow: budgetLeft }} /> : null}
      </div>
      <ul>
        {parts.map(([position, dollars]) => (
          <li key={position} class="ot-hue" data-pos={position}>
            {position} <b>${dollars}</b>
          </li>
        ))}
        {budgetLeft > 0 ? (
          <li>
            Not spent <b>${budgetLeft}</b>
          </li>
        ) : null}
      </ul>
      {props.against ? (
        <ul class="otp-against" aria-label="Against your plan">
          {props.against.map((line) => (
            <li key={line.on}>
              Planned <b>${line.planned}</b> on {line.on}, spent <b>${line.spent}</b>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

/** The end card's heading row: the grade, how it compares and what was taken on advice. */
function FinishTop({
  result,
  past,
  noReport,
}: {
  readonly result: PastDraft | null;
  readonly past: readonly PastDraft[];
  readonly noReport: boolean;
}): JSX.Element {
  return (
    <div class="otp-finish-top">
      {result === null ? null : <GradeTile grade={result.grade} big />}
      <div>
        <h2 id="otp-finish-title">Draft complete</h2>
        <p role="status">
          {result === null
            ? noReport
              ? "There is no grade for this draft."
              : "Your grade is on its way."
            : compared(result, past)}
        </p>
        {result === null || result.helped === 0 ? null : (
          <p class="otp-note">{helpedWords(result.helped)}</p>
        )}
      </div>
      {result === null ? null : <Agreed choices={result.choices} />}
      {result === null ? null : <SinceThen result={result} past={past} />}
    </div>
  );
}

export function Finished(props: {
  readonly api: Client;
  readonly draftId: string;
  readonly teams: number;
  /** The person's money at the end; null after a snake draft. */
  readonly auction: AuctionOut | null;
  readonly mine: readonly PracticePick[];
  /** Its whole board, for the picture; null until every pick is in. */
  readonly board?: BoardData | null;
  /** This draft as it is kept; null until its report is in. */
  readonly result: PastDraft | null;
  /** The server said there will be no report. */
  readonly noReport: boolean;
  readonly past: readonly PastDraft[];
  /** What it was started with; null when this browser doesn't know (then only New draft). */
  readonly settings: PracticeSettings | null;
  readonly onStarted: (draft: PracticeState, settings?: PracticeSettings) => void;
  /** This browser's storage, for the league to go back to. */
  readonly storage: Parameters<typeof NextRow>[0]["storage"];
}): JSX.Element {
  const { result, past } = props;
  useEndHeading("otp-finish-title");
  const grades = result === null ? new Map<number, string>() : gradesBySpot(result.kind, past);
  return (
    <section class="otp-finish" aria-labelledby="otp-finish-title">
      <FinishTop result={result} past={past} noReport={props.noReport} />
      {result === null ? null : <PastChart draft={result} past={past} />}
      {props.auction === null ? null : (
        <Spent
          auction={props.auction}
          mine={props.mine}
          against={againstPlan(props.storage, props.settings, props.auction.budget, props.mine)}
        />
      )}
      {props.board ? <BoardButton board={props.board} /> : null}
      {props.settings === null ? null : (
        <Again
          api={props.api}
          teams={props.teams}
          auction={props.auction !== null}
          settings={props.settings}
          grades={grades}
          onStarted={props.onStarted}
        />
      )}
      {props.auction === null ? (
        <TryDifferently
          api={props.api}
          draftId={props.draftId}
          teams={props.teams}
          mine={props.mine}
          helped={result?.helped ?? 0}
          settings={props.settings}
          storage={props.storage}
          onStarted={props.onStarted}
        />
      ) : null}
      <NextRow storage={props.storage} />
    </section>
  );
}
