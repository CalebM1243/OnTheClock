/** Before it is switched on: what it does, and the button. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { MondayOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { Client, Team } from "../practice/load";
import { teamOf } from "../practice/team-of";
import type { LeagueSetup } from "../site/league-setup";
import { sleeperUserOf } from "../site/league-link";
import { switchOn, teamsOf, type League } from "./load";
import { failedWords } from "./use-monday";

function Choose(props: {
  readonly label: string;
  readonly value: string;
  readonly none: string;
  readonly options: readonly (readonly [string, string])[];
  readonly onPick: (value: string) => void;
}): JSX.Element {
  return (
    <label class="omo-choose">
      {props.label}
      <select value={props.value} onChange={(e) => props.onPick(e.currentTarget.value)}>
        <option value="">{props.none}</option>
        {props.options.map(([value, words]) => (
          <option key={value} value={value}>
            {words}
          </option>
        ))}
      </select>
    </label>
  );
}

/** A Sleeper league's teams, and yours when your username names it. */
function useTeams(client: Client, league: League, user: string | null) {
  const [teams, setTeams] = useState<readonly Team[]>([]);
  const [team, setTeam] = useState("");
  const [problem, setProblem] = useState("");
  useEffect(() => {
    if (league.platform !== "sleeper") return undefined;
    let live = true;
    void teamsOf(client, league).then((answer) => {
      if (!live) return;
      if (!answer.ok) return void setProblem(answer.message);
      setTeams(answer.value);
      setTeam(teamOf(answer.value, user) ?? "");
    });
    return () => {
      live = false;
    };
  }, []);
  return { teams, team, setTeam, problem };
}

export function Start(props: {
  readonly client: Client;
  readonly league: League;
  readonly setup: LeagueSetup;
  readonly storage: TextStore;
  readonly onStarted: (got: MondayOut) => void;
}): JSX.Element {
  const { client, league, setup } = props;
  const [spot, setSpot] = useState(setup.slot > 0 ? String(setup.slot) : "");
  const [user] = useState(() => sleeperUserOf(props.storage));
  const { teams, team, setTeam, problem } = useTeams(client, league, user);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const sleeper = league.platform === "sleeper";
  const start = (): void => {
    setBusy(true);
    setSaid("");
    void switchOn(client, {
      platform: league.platform,
      league: league.id,
      team: sleeper ? team : null,
      slot: spot === "" ? null : Number(spot),
    }).then((answer) => {
      setBusy(false);
      if (answer.ok) props.onStarted(answer.value);
      else setSaid(failedWords(answer.status, answer.message));
    });
  };
  return (
    <section class="ots-card omo-start" aria-labelledby="omo-start">
      <h2 id="omo-start">See whom you'd get, every Monday</h2>
      <p>
        We draft your whole league once a week, with your leaguemates' styles where we know them and
        your top advice for each of your picks.
      </p>
      <p>
        The luck is the same each time. So when your team changes, it is because players moved up or
        down that week, and we tell you which.
      </p>
      <div class="omo-form">
        {sleeper && (
          <Choose
            label="Your team"
            none="Choose one"
            value={team}
            options={teams.map((t) => [t.teamId, t.name])}
            onPick={setTeam}
          />
        )}
        <Choose
          label="Your draft spot, if the order isn't set yet"
          none="I don't know it"
          value={spot}
          options={Array.from({ length: setup.teams }, (_, i) => [String(i + 1), String(i + 1)])}
          onPick={setSpot}
        />
      </div>
      <p class="omo-actions">
        <button
          type="button"
          class="ot-btn"
          data-kind="primary"
          disabled={busy || (sleeper && team === "")}
          onClick={start}
        >
          Draft my league every Monday
        </button>
      </p>
      <p role="status">{said || problem}</p>
      <p class="omo-note">
        We keep up to 40 weeks, for you only. Stop it any time and they are deleted.
      </p>
    </section>
  );
}
