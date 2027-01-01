/**
 * "Which team is yours?" (issue #1707): a league link without a username leads to the
 * league's teams, and a tap opens the league as that team's manager. Team, league and
 * manager names are other people's text: shown as text only, never as HTML.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { SleeperLeagueTeams, SleeperTeamChoice } from "../core/api.gen";
import { AgainButton } from "../site/AgainButton";
import { Icon } from "../site/Icon";
import { KeyForm } from "../site/KeyForm";
import { failure, LOAD_TIMEOUT_MS, request, type Failure, type LeagueFetch } from "./load";
import { TeamRow } from "./TeamRow";

type Teams =
  | { readonly kind: "ok"; readonly league: SleeperLeagueTeams }
  | { readonly kind: "gone" }
  | Failure;

const UNEXPECTED = "Sleeper sent something we can't read. Try again in a minute.";
const NO_NAME = "We couldn't open that team. Try again in a minute.";

interface Reading {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly leagueId: string;
}

/** The league's teams; with `roster`, that team also says which `user` opens it. */
function loadTeams(from: Reading, roster?: number): Promise<Teams> {
  const chosen = roster === undefined ? "" : `?roster=${roster}`;
  return request<Teams>(
    from.fetch,
    from.serverUrl,
    from.token,
    `/api/v1/sleeper/leagues/${encodeURIComponent(from.leagueId)}/teams${chosen}`,
    async (answer, sent) => {
      if (answer.status === 404) return { kind: "gone" };
      if (answer.status !== 200) return failure(answer.status, sent, UNEXPECTED);
      const body = (await answer.json()) as Partial<SleeperLeagueTeams> | null;
      return Array.isArray(body?.teams)
        ? { kind: "ok", league: body as SleeperLeagueTeams }
        : { kind: "problem", message: UNEXPECTED };
    },
    LOAD_TIMEOUT_MS,
  );
}

const teamName = (team: SleeperTeamChoice): string => team.name ?? `Team ${team.roster}`;

export interface Picked {
  readonly user: string;
  readonly team: string;
  /** The league's name, when Sleeper has one. */
  readonly league: string | null;
}

/** A tap on a team: asks who to open it as. The list stays while that is read. */
function usePick(from: Reading, onPick: (picked: Picked) => void) {
  const [picking, setPicking] = useState<number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  const pick = (team: SleeperTeamChoice, league: string | null): void => {
    setPicking(team.roster);
    setProblem(null);
    void loadTeams(from, team.roster).then((result) => {
      if (!live.current) return;
      setPicking(null);
      const user =
        result.kind === "ok"
          ? result.league.teams.find((t) => t.roster === team.roster)?.user
          : null;
      if (user) onPick({ user, team: teamName(team), league });
      else setProblem(result.kind === "problem" ? result.message : NO_NAME);
    });
  };
  return { picking, problem, pick };
}

export function TeamPick(
  props: Reading & {
    readonly onKey: (key: string) => void;
    readonly onPick: (picked: Picked) => void;
    /** Back to the box with the link. */
    readonly onBack: () => void;
  },
): JSX.Element {
  const { leagueId, token, onPick } = props;
  const [teams, setTeams] = useState<Teams | null>(null);
  const [attempt, setAttempt] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  // The box that was submitted is gone: the reader goes on from the question.
  useEffect(() => heading.current?.focus(), []);
  useEffect(() => {
    let current = true;
    setTeams(null);
    void loadTeams(props).then((result) => {
      if (current) setTeams(result);
    });
    return () => {
      current = false;
    };
  }, [leagueId, token, attempt]);
  const { picking, problem, pick } = usePick(props, onPick);
  return (
    <div class="otl-teampick">
      <h2 ref={heading} tabIndex={-1}>
        Which team is yours?
      </h2>
      {teams === null && (
        <p class="ots-status" data-loading tabIndex={-1}>
          Looking for the teams…
        </p>
      )}
      {teams?.kind === "needs-key" && <KeyForm wrongKey={teams.wrongKey} onKey={props.onKey} />}
      {teams?.kind === "gone" && (
        <div role="alert">
          <h3>This league isn&apos;t here any more</h3>
          <p>It was deleted, or your team is no longer in it.</p>
        </div>
      )}
      {(teams?.kind === "problem" || teams?.kind === "stale") && (
        <>
          <p class="otd-problem" role="alert">
            {teams.message}
          </p>
          <AgainButton what="teams" onClick={() => setAttempt((n) => n + 1)} />
        </>
      )}
      {teams?.kind === "ok" && <Teams league={teams.league} picking={picking} onPick={pick} />}
      {problem !== null && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
      <button type="button" class="ot-btn" data-kind="quiet" onClick={props.onBack}>
        Not here? Check the link
      </button>
    </div>
  );
}

function Teams(props: {
  readonly league: SleeperLeagueTeams;
  readonly picking: number | null;
  readonly onPick: (team: SleeperTeamChoice, league: string | null) => void;
}): JSX.Element {
  const { league, picking } = props;
  const count = `${league.teams.length} ${league.teams.length === 1 ? "team" : "teams"}`;
  return (
    <>
      <p class="otl-note">{league.name === null ? count : `${league.name} · ${count}`}</p>
      <ul class="otl-leagues" aria-label="Teams in this league">
        {league.teams.map((team) => (
          <li key={team.roster}>
            {team.taken ? (
              <button
                type="button"
                disabled={picking !== null}
                data-busy={picking === team.roster}
                onClick={() => props.onPick(team, league.name)}
              >
                <TeamRow team={team.roster} name={teamName(team)}>
                  <span class="otl-league-meta">{team.manager}</span>
                </TeamRow>
                <Icon name="chevron-right" />
              </button>
            ) : (
              <div class="otl-untaken">
                <TeamRow team={team.roster} name={teamName(team)}>
                  <span class="otl-league-meta">No manager</span>
                </TeamRow>
              </div>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
