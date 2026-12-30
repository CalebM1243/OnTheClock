/** The end of a practice draft: how it went against the ones before, and the next one a
 * tap away, from the same spot or another. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { FillButton, otherSpot } from "../board/plan/FillButton";
import { fromPicks } from "../board/plan/fill";
import { leagueKey, MAX_ROUNDS } from "../board/plan/model";
import type { AuctionOut } from "../core/api.gen";
import { loadSetup } from "../site/league-setup";
import { BoardButton } from "../share/BoardButton";
import type { BoardData } from "../share/board-data";
import { bareId } from "../core/player-id";
import { shortName } from "../core/short-name";
import { Pic } from "../ui/pics";
import { Position } from "./Position";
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
import { AgainstPlan } from "./Against";
import {
  compared,
  gradesBySpot,
  helpedWords,
  kindOfSettings,
  pickedAt,
  placed,
  type PastDraft,
} from "./past-list";
import { useEndHeading } from "./place";
import { useFilling } from "./start-round";
import { StartProblem } from "./Setup";
import { NO_SPOT, SpotChoice } from "./Spot";

function againWords(busy: boolean, from: number | undefined, filling: string | undefined): string {
  if (busy) return filling ?? "The other teams are drafting…";
  return from === undefined ? "Draft again" : `Again from round ${from}`;
}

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
  const filling = useFilling(api, busy && settings.startRound !== undefined);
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
        {againWords(busy, settings.startRound, filling)}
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
  readonly against?: JSX.Element | null;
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
      {props.against}
    </section>
  );
}

/** The end card's heading row: the grade and the place, large, how it compares and what was
 * taken on advice. The grade's tile is there from the start, so nothing moves when it comes. */
function FinishTop({
  result,
  past,
  noReport,
  clockLine,
}: {
  readonly result: PastDraft | null;
  readonly past: readonly PastDraft[];
  readonly noReport: boolean;
  readonly clockLine: string | null;
}): JSX.Element {
  // Only a grade the person waited for settles in; an older draft's is simply there.
  const [waited] = useState(result === null);
  return (
    <div class="otp-finish-top" data-came={waited && result !== null}>
      {result !== null ? (
        <GradeTile grade={result.grade} big />
      ) : noReport ? null : (
        <span class="otp-grade-wait" aria-hidden="true" />
      )}
      <div>
        <h2 id="otp-finish-title">Draft complete</h2>
        <div role="status">
          {result === null ? (
            <p>{noReport ? "There is no grade for this draft." : "Your grade is on its way."}</p>
          ) : (
            <>
              <strong class="otp-finish-place">{placed(result)}</strong>{" "}
              <span class="otp-finish-words">{compared(result, past)}</span>
            </>
          )}
        </div>
        {result === null || result.helped + (result.picked ?? 0) === 0 ? null : (
          <p class="otp-note">{helpedWords(result.helped + (result.picked ?? 0))}</p>
        )}
        {clockLine === null ? null : <p class="otp-note">{clockLine}</p>}
      </div>
      {result === null ? null : <Agreed choices={result.choices} />}
      {result === null ? null : <SinceThen result={result} past={past} />}
    </div>
  );
}

/** The team just drafted, as a row of faces: as many as the width has room for, the first
 * picks first (in an auction, the dearest). The whole team is in the list further down. */
function TeamRow(props: {
  readonly mine: readonly PracticePick[];
  readonly teams: number;
  readonly auction: boolean;
}): JSX.Element | null {
  if (props.mine.length === 0) return null;
  const team = props.auction
    ? [...props.mine].sort((a, b) => (b.price ?? 0) - (a.price ?? 0))
    : props.mine;
  return (
    <ol
      class="otp-finish-team"
      aria-label={props.auction ? "Your team, most paid first" : "Your team, in the order picked"}
    >
      {team.map((pick) => (
        <li key={pick.pickNo}>
          <Pic
            size="l"
            player={{
              playerId: bareId(pick.playerId ?? ""),
              name: pick.name,
              position: pick.position,
              team: pick.nflTeam,
            }}
          />
          <b>
            {/* A defense by its nickname: "Jaguars". */}
            {pick.position === "DEF"
              ? pick.name.split(" ").at(-1)
              : shortName(pick.name, pick.position)}
          </b>
          <span>
            <Position position={pick.position} /> {pickedAt(pick, props.teams)}
          </span>
        </li>
      ))}
    </ol>
  );
}

/** "Use these picks as my plan", after a snake draft of the person's own league; one with
 * typed settings has no league to keep a plan for. */
function UsePicks(props: {
  readonly api: Client;
  readonly storage: Parameters<typeof NextRow>[0]["storage"];
  readonly settings: PracticeSettings | null;
  readonly auction: AuctionOut | null;
  readonly result: PastDraft | null;
  readonly mine: readonly PracticePick[];
}): JSX.Element | null {
  const { api, settings } = props;
  if (props.auction !== null || settings === null) return null;
  if (!settings.sleeperLeague && !settings.espnLeague) return null;
  const league = kindOfSettings(settings);
  const setup = loadSetup(props.storage);
  const mine = leagueKey(setup.source) === league ? setup.slot : 0;
  return (
    <FillButton
      server={{ fetch: api.fetch, serverUrl: api.baseUrl, token: api.token }}
      label="Use these picks as my plan"
      warn={otherSpot(props.result?.slot ?? settings.slot ?? 0, mine)}
      fill={() => ({ league, found: fromPicks(props.mine), count: MAX_ROUNDS, spot: mine })}
    />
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
  /** How the time went, in a draft with a pick clock. */
  readonly clockLine?: string | null;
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
      <FinishTop
        result={result}
        past={past}
        noReport={props.noReport}
        clockLine={props.clockLine ?? null}
      />
      {result === null ? null : <PastChart draft={result} past={past} />}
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
      <UsePicks {...props} />
      {props.board ? <BoardButton board={props.board} /> : null}
      <TeamRow mine={props.mine} teams={props.teams} auction={props.auction !== null} />
      {props.auction === null ? null : (
        <Spent
          auction={props.auction}
          mine={props.mine}
          against={
            props.settings && (
              <AgainstPlan
                api={props.api}
                storage={props.storage}
                settings={props.settings}
                budget={props.auction.budget}
                mine={props.mine}
              />
            )
          }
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
