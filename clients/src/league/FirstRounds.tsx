/**
 * The card before a draft: the first six rounds played out many times from the person's
 * spot (issue #2379). Nothing is asked for until "Play it out" is pressed.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { fromRows } from "../board/plan/fill";
import type { FirstRoundsOut } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { PlayerPic } from "../ui/PlayerPic";
import type { Client } from "../practice/load";
import type { LeagueSetup } from "../site/league-setup";
import { LeftOut, tapped, UsePlan, Waiting, when, type PlanFor } from "./first-parts";
import { pressed, rows, type Asked, type Choice, type Row } from "./first-rounds";
import { Spot } from "./SpotPick";
import { comparable } from "./starts";
import { usePlay, type Phase } from "./use-play";
import { useStarts, WaysToStart } from "./WaysToStart";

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
      <LeftOut notes={played.leftOut ?? []} />
    </>
  );
}

/** What we'd do ourselves, every time. */
function OurWay(props: {
  readonly phase: Phase;
  readonly start: () => void;
  readonly stop: (keep: boolean) => void;
  readonly plan: PlanFor;
}): JSX.Element {
  const { phase, start, stop, plan } = props;
  return (
    <>
      {phase.kind === "idle" && (
        <p>We can draft them many times from your spot and show who you end up with.</p>
      )}
      {phase.kind === "working" && (
        <Waiting
          what="Playing it out"
          done={phase.done}
          total={phase.total}
          note={
            phase.played === undefined
              ? "The first ones show soon, and it waits while a live draft is on."
              : "The numbers change as more come in."
          }
          onStop={() => stop(true)}
        />
      )}
      {phase.kind === "failed" && <p role="alert">{phase.message}</p>}
      {phase.played !== undefined && (
        <Played played={phase.played} plan={phase.kind === "working" ? null : plan} />
      )}
      {(phase.kind === "idle" || phase.kind === "failed") && (
        <button type="button" class="ot-btn" disabled={plan.asked.spot === 0} onClick={start}>
          {phase.kind === "failed" ? "Try again" : "Play it out"}
        </button>
      )}
    </>
  );
}

const VIEWS = ["What we'd do", "Compare ways to start"] as const;

export function FirstRounds(props: {
  readonly client: Client;
  readonly asked: Asked;
  /** The league's settings; without them, or for a league whose starts can't be compared,
   * there is one way to look. */
  readonly setup?: LeagueSetup;
}): JSX.Element {
  const { client, setup } = props;
  const [chosen, setChosen] = useState(0);
  const [view, setView] = useState(0);
  const spot = props.asked.spot > 0 ? props.asked.spot : chosen;
  const asked = { ...props.asked, spot };
  const ours = usePlay(client, asked);
  const ways = useStarts(client, asked);
  const plan = { client, asked };
  // One thing of a person's is played at a time: the one left is stopped.
  const look = (next: number): void => {
    if (next === view) return;
    if (ours.phase.kind === "working") ours.stop(true);
    if (ways.phase.kind === "working") ways.stop();
    setView(next);
  };
  return (
    <section class="ots-card otl-first" aria-labelledby="otl-first-title">
      <h2 id="otl-first-title">Your first six rounds</h2>
      {setup === undefined || !comparable(setup) ? null : (
        <div class="ot-seg otl-first-views" role="group" aria-label="Your first six rounds">
          {VIEWS.map((words, i) => (
            <button key={words} type="button" aria-pressed={view === i} onClick={() => look(i)}>
              {words}
            </button>
          ))}
        </div>
      )}
      {props.asked.spot > 0 ? null : (
        <Spot
          teams={props.asked.teams}
          spot={chosen}
          onPick={(next) => {
            ours.stop(false);
            ways.clear();
            setChosen(next);
          }}
        />
      )}
      {view === 0 || setup === undefined ? (
        <OurWay phase={ours.phase} start={ours.start} stop={ours.stop} plan={plan} />
      ) : (
        <WaysToStart ways={ways} plan={plan} setup={setup} />
      )}
    </section>
  );
}
