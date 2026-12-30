/** What an empty plan starts with (#3151): the first six rounds, the last practice draft of
 * this league, or filling it in by hand. */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { Spot } from "../../league/SpotPick";
import { usePlay } from "../../league/use-play";
import { rows, type Asked } from "../../league/first-rounds";
import type { TextStore } from "../../dashboard/remembered";
import type { Client, PracticeFetch } from "../../practice/load";
import { loadPast, type PastDraft } from "../../practice/past-list";
import { SLEEPER_USER_KEY } from "../../site/league-link";
import type { LeagueSetup } from "../../site/league-setup";
import { otherSpot } from "./FillButton";
import { fromPast, fromRows, type Fill, type Found } from "./fill";
import type { PlanServer } from "./load";
import { leagueKey } from "./model";

/** Whether this kind of league's first rounds can be played at all. */
export const canPlay = ({ source }: LeagueSetup): boolean =>
  source.kind === "sleeper" || source.kind === "espn";

/** Whose first rounds can be played from here: a snake league of Sleeper or ESPN whose
 * spot is known. */
export function firstAsked(
  setup: LeagueSetup,
  storage: TextStore,
  slot: number = setup.slot,
): Asked | null {
  const { source } = setup;
  if (source.kind !== "sleeper" && source.kind !== "espn") return null;
  if (slot === 0) return null;
  return {
    platform: source.kind,
    leagueId: source.id,
    user: storage.getItem(SLEEPER_USER_KEY) ?? "",
    spot: slot,
    teams: setup.leagueTeams ?? setup.teams,
  };
}

/** The newest practice draft of this league that this browser kept. */
export function lastPractice(setup: LeagueSetup, storage: TextStore): PastDraft | null {
  const kind = leagueKey(setup.source);
  return loadPast(storage).find((d) => d.kind === kind && !d.auction) ?? null;
}

export function Starters(props: {
  readonly setup: LeagueSetup;
  readonly server: PlanServer;
  readonly asked: Asked | null;
  readonly past: PastDraft | null;
  readonly count: number;
  readonly busy: boolean;
  readonly onFill: (fill: Fill) => void;
  readonly onMyself: () => void;
  /** The spot picked here, while the league has none. */
  readonly spot: number;
  readonly onSpot: (spot: number) => void;
}): JSX.Element {
  const { setup, asked, past, count, busy } = props;
  const fill = (found: readonly Found[]): void =>
    props.onFill({
      league: leagueKey(setup.source),
      found,
      count,
      spot: asked?.spot ?? setup.slot,
    });
  const warn = past === null ? null : otherSpot(past.slot, setup.slot);
  return (
    <div class="otbp-start">
      {setup.slot === 0 && canPlay(setup) && (
        <Spot teams={setup.leagueTeams ?? setup.teams} spot={props.spot} onPick={props.onSpot} />
      )}
      {asked === null ? null : <FromRounds {...props} asked={asked} onFound={fill} />}
      {past === null ? null : (
        <>
          {warn === null ? null : <p>{warn}</p>}
          <button type="button" class="ot-btn" disabled={busy} onClick={() => fill(fromPast(past))}>
            Start from my last practice draft ({past.grade}, spot {past.slot})
          </button>
        </>
      )}
      <button type="button" class="otb-link" onClick={props.onMyself}>
        Fill it in myself
      </button>
    </div>
  );
}

/** Plays the first rounds (at once when they were played today), then fills the plan. */
function FromRounds(props: {
  readonly server: PlanServer;
  readonly asked: Asked;
  readonly busy: boolean;
  readonly onFound: (found: readonly Found[]) => void;
}): JSX.Element {
  const { server, asked } = props;
  const client: Client = {
    fetch: server.fetch as PracticeFetch,
    baseUrl: server.serverUrl,
    token: server.token,
  };
  const { phase, start, stop } = usePlay(client, asked);
  const done = phase.kind === "done" ? phase.played : null;
  useEffect(() => {
    if (done !== null) props.onFound(fromRows(rows(done.runs, done.rounds, []), []));
  }, [done]);
  if (phase.kind === "working")
    return (
      <p role="status">
        Playing it out{phase.total > 0 ? `: ${phase.done} of ${phase.total} drafts` : "…"}{" "}
        <button type="button" class="otb-link" onClick={() => stop(false)}>
          Stop
        </button>
      </p>
    );
  return (
    <>
      {phase.kind === "failed" && <p role="alert">{phase.message}</p>}
      <button type="button" class="ot-btn" disabled={props.busy} onClick={start}>
        Start from my first six rounds
      </button>
    </>
  );
}
