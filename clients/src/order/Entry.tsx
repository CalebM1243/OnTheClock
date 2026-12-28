/** The teams: a field a line or a pasted list, how they are drawn, and the Draw button. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { LeagueFetch } from "../league/load";
import { useAccountProbe } from "../site/account-probe";
import { loadSetupWithLeague } from "../site/league-link";
import type { TextStore } from "../dashboard/remembered";
import { loadRemembered } from "../dashboard/remembered";
import {
  cleanTeam,
  firstOdds,
  MAX_BALLS,
  MAX_NAME,
  MAX_TEAMS,
  MIN_TEAMS,
  parseList,
  percentText,
} from "./draw";
import { BLANK, ballsOf, type Kept, type Team } from "./keep";
import { loadNames, type OwnLeague } from "./league";

export interface Door {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly storage: TextStore;
}

/** The teams that have a name. */
export const named = (teams: readonly Team[]): readonly Team[] =>
  teams
    .map((team) => ({ name: cleanTeam(team.name), balls: team.balls }))
    .filter((team) => team.name !== "");

/** Why nothing can be drawn yet, or null. */
function short(count: number): string | null {
  if (count < MIN_TEAMS) return `Name at least ${MIN_TEAMS} teams.`;
  if (count > MAX_TEAMS) return `${MAX_TEAMS} teams at most. Take ${count - MAX_TEAMS} out.`;
  return null;
}

const teamsFrom = (names: readonly string[]): Team[] =>
  names.map((name) => ({ name: cleanTeam(name), balls: 1 }));

function Fill(props: Door & { readonly onNames: (teams: Team[]) => void }): JSX.Element | null {
  const probe = useAccountProbe();
  const token = loadRemembered(props.storage).token;
  const { source } = loadSetupWithLeague(props.storage);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const signedIn = token !== "" || probe?.signedIn === true;
  if (!signedIn || (source.kind !== "sleeper" && source.kind !== "espn")) return null;
  const league: OwnLeague = { kind: source.kind, id: source.id };
  const fill = (): void => {
    setBusy(true);
    setProblem("");
    void loadNames(props.fetch, props.serverUrl, token, league).then((got) => {
      setBusy(false);
      if (got.kind === "ok") props.onNames(teamsFrom(got.names));
      else
        setProblem(got.kind === "needs-key" ? "Sign in again, then try once more." : got.message);
    });
  };
  return (
    <>
      <button type="button" class="ot-btn" aria-busy={busy} disabled={busy} onClick={fill}>
        {busy ? "Reading your league…" : "Fill in from my league"}
      </button>
      {problem !== "" && (
        <p class="oto-problem" role="alert">
          {problem}
        </p>
      )}
    </>
  );
}

function Paste(props: { readonly onNames: (teams: Team[]) => void }): JSX.Element {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const names = parseList(text);
  return (
    <details class="oto-paste" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Paste a list</summary>
      <label>
        <span>One team a line, or with commas between</span>
        <textarea rows={6} value={text} onInput={(e) => setText(e.currentTarget.value)} />
      </label>
      <button
        type="button"
        class="ot-btn"
        disabled={names.length === 0}
        onClick={() => {
          props.onNames(teamsFrom(names));
          setText("");
          setOpen(false);
        }}
      >
        Use this list
      </button>
    </details>
  );
}

interface RowProps {
  readonly team: Team;
  readonly place: number;
  /** His chance of the first pick, or null when everyone has the same. */
  readonly chance: string | null;
  readonly onChange: (team: Team) => void;
  readonly onRemove: () => void;
}

function Row(props: RowProps): JSX.Element {
  const { team, place, chance } = props;
  return (
    <li class="oto-team">
      <input
        class="oto-name"
        type="text"
        aria-label={`Team ${place}`}
        placeholder={`Team ${place}`}
        maxLength={MAX_NAME}
        autoComplete="off"
        value={team.name}
        onInput={(e) => props.onChange({ ...team, name: e.currentTarget.value })}
      />
      <button
        type="button"
        class="ot-btn oto-remove"
        data-kind="quiet"
        aria-label={`Remove team ${place}`}
        onClick={props.onRemove}
      >
        ×
      </button>
      {chance !== null && (
        <span class="oto-balls">
          <label>
            Balls{" "}
            <input
              type="number"
              inputMode="numeric"
              min={0}
              max={MAX_BALLS}
              aria-label={`Balls for team ${place}`}
              value={team.balls}
              onChange={(e) => {
                const typed = e.currentTarget.valueAsNumber;
                const balls = Number.isNaN(typed) ? 0 : ballsOf(typed);
                e.currentTarget.value = String(balls);
                props.onChange({ ...team, balls });
              }}
            />
          </label>
          <span class="oto-chance">{chance}</span>
        </span>
      )}
    </li>
  );
}

/** Each field's chance of the first pick; a field without a name has none. */
function chances(teams: readonly Team[], weighted: boolean): (string | null)[] {
  if (!weighted) return teams.map(() => null);
  const has = teams.map((team) => cleanTeam(team.name) !== "");
  const odds = firstOdds(teams.filter((_, i) => has[i]).map((team) => team.balls));
  let next = 0;
  return teams.map((_, i) => (has[i] ? `${percentText(odds[next++] ?? 0)} for pick 1` : ""));
}

/** The kind of draw, and the button that draws. */
function How(props: {
  readonly kept: Kept;
  readonly onChange: (kept: Kept) => void;
  readonly onDraw: () => void;
  /** Why nothing can be drawn yet, or null. */
  readonly why: string | null;
}): JSX.Element {
  const { kept, onChange, why } = props;
  const { weighted } = kept;
  return (
    <section class="ots-card oto-card" aria-labelledby="oto-how">
      <h2 id="oto-how">How</h2>
      <div class="ot-seg" role="group" aria-label="Kind of draw">
        {(
          [
            [false, "Same chance"],
            [true, "More chance for some"],
          ] as const
        ).map(([value, label]) => (
          <button
            key={label}
            type="button"
            aria-pressed={weighted === value}
            onClick={() => onChange({ ...kept, weighted: value })}
          >
            {label}
          </button>
        ))}
      </div>
      <p class="oto-note">
        {weighted
          ? "A team with more balls is likelier to pick early. A team with none picks after everyone who has some."
          : "Every team is as likely to get each pick."}
      </p>
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        aria-disabled={why !== null}
        aria-describedby={why === null ? undefined : "oto-why"}
        onClick={() => why === null && props.onDraw()}
      >
        Draw the order
      </button>
      {why !== null && (
        <p class="oto-note" id="oto-why">
          {why}
        </p>
      )}
    </section>
  );
}

export function Entry(
  props: Door & {
    readonly kept: Kept;
    readonly onChange: (kept: Kept) => void;
    readonly onDraw: () => void;
  },
): JSX.Element {
  const { kept, onChange } = props;
  const { teams, weighted } = kept;
  const set = (next: readonly Team[]): void => onChange({ ...kept, teams: next });
  const why = short(named(teams).length);
  const chance = chances(teams, weighted);
  return (
    <>
      <section class="ots-card oto-card" aria-labelledby="oto-teams">
        <h2 id="oto-teams">Teams</h2>
        <Fill {...props} onNames={set} />
        <Paste onNames={set} />
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (teams.length < MAX_TEAMS) set([...teams, BLANK]);
          }}
        >
          <ol class="oto-teams">
            {teams.map((team, i) => (
              <Row
                key={i}
                team={team}
                place={i + 1}
                chance={chance[i] ?? null}
                onChange={(changed) => set(teams.map((t, j) => (j === i ? changed : t)))}
                onRemove={() => set(teams.filter((_, j) => j !== i))}
              />
            ))}
          </ol>
          <button type="submit" class="ot-btn" disabled={teams.length >= MAX_TEAMS}>
            Add a team
          </button>
        </form>
      </section>
      <How {...props} why={why} />
    </>
  );
}
