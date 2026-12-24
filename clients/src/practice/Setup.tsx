/** The practice page's first screen: the league to practice in. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import {
  DEFAULT_SETTINGS,
  espnLeagues,
  leagueIdFromInput,
  leagueTeams,
  startPractice,
  type Client,
  type EspnLeague,
  type PracticeSettings,
  type PracticeState,
  type Team,
} from "./load";

type Mode = "settings" | "league" | "espn";

const MODES: readonly (readonly [Mode, string])[] = [
  ["settings", "Settings"],
  ["league", "Sleeper league"],
  ["espn", "ESPN league"],
];

function Choice<T extends string | number>(props: {
  readonly label: string;
  readonly value: T;
  readonly options: readonly (readonly [T, string])[];
  readonly onChange: (value: T) => void;
}): JSX.Element {
  return (
    <label>
      {props.label}
      <select
        value={String(props.value)}
        onChange={(event) => {
          const raw = event.currentTarget.value;
          const found = props.options.find(([value]) => String(value) === raw);
          if (found !== undefined) props.onChange(found[0]);
        }}
      >
        {props.options.map(([value, text]) => (
          <option key={String(value)} value={String(value)}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

const range = (from: number, to: number): number[] =>
  Array.from({ length: to - from + 1 }, (_, i) => from + i);

function SettingsFields(props: {
  readonly settings: PracticeSettings;
  readonly onChange: (settings: PracticeSettings) => void;
}): JSX.Element {
  const s = props.settings;
  const set = (change: Partial<PracticeSettings>): void => props.onChange({ ...s, ...change });
  const slots: (readonly [number, string])[] = [
    [0, "Random"],
    ...range(1, s.teams).map((n) => [n, `Pick ${n}`] as const),
  ];
  return (
    <div class="otp-grid">
      <Choice
        label="Teams"
        value={s.teams}
        options={range(8, 16).map((n) => [n, `${n}`] as const)}
        onChange={(teams) =>
          set({ teams, slot: s.slot !== null && s.slot > teams ? null : s.slot })
        }
      />
      <Choice
        label="Your draft spot"
        value={s.slot ?? 0}
        options={slots}
        onChange={(slot) => set({ slot: slot === 0 ? null : slot })}
      />
      <Choice
        label="Scoring"
        value={s.scoring}
        options={[
          ["ppr", "PPR"],
          ["half", "Half PPR"],
          ["std", "Standard"],
        ]}
        onChange={(scoring) => set({ scoring })}
      />
      <Choice
        label="Quarterbacks"
        value={s.lineup}
        options={[
          ["1qb", "1 QB"],
          ["sf", "Superflex"],
          ["2qb", "2 QB"],
        ]}
        onChange={(lineup) => set({ lineup })}
      />
      <Choice
        label="Flex spots"
        value={s.flex}
        options={range(0, 3).map((n) => [n, `${n}`] as const)}
        onChange={(flex) => set({ flex })}
      />
      <Choice
        label="Bench"
        value={s.bench}
        options={range(0, 12).map((n) => [n, `${n}`] as const)}
        onChange={(bench) => set({ bench })}
      />
      <Choice
        label="TE premium"
        value={s.tePremium}
        options={[
          [0, "None"],
          [0.5, "+0.5 per catch"],
          [1, "+1 per catch"],
        ]}
        onChange={(tePremium) => set({ tePremium })}
      />
      <Choice
        label="Kicker"
        value={s.kicker ? "yes" : "no"}
        options={[
          ["yes", "Yes"],
          ["no", "No kicker"],
        ]}
        onChange={(kicker) => set({ kicker: kicker === "yes" })}
      />
    </div>
  );
}

/** Snake or auction, and an auction's money. */
function KindFields(props: {
  readonly settings: PracticeSettings;
  readonly onChange: (settings: PracticeSettings) => void;
}): JSX.Element {
  const s = props.settings;
  return (
    <div class="otp-grid">
      <Choice
        label="Draft type"
        value={s.draftType}
        options={[
          ["snake", "Snake"],
          ["auction", "Auction"],
        ]}
        onChange={(draftType) => props.onChange({ ...s, draftType })}
      />
      {s.draftType === "auction" ? (
        <Choice
          label="Budget"
          value={s.budget}
          options={[100, 200, 300, 500, 1000].map((n) => [n, `$${n}`] as const)}
          onChange={(budget) => props.onChange({ ...s, budget })}
        />
      ) : null}
    </div>
  );
}

function LeagueFields(props: {
  readonly api: Client;
  readonly onChoose: (league: string | null, team: string | null) => void;
}): JSX.Element {
  const [link, setLink] = useState("");
  const [teams, setTeams] = useState<readonly Team[] | null>(null);
  const [team, setTeam] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A message from before a new key no longer holds.
  useEffect(() => setProblem(null), [props.api]);
  const find = async (): Promise<void> => {
    const league = leagueIdFromInput(link);
    if (league === null) {
      setProblem("That is not a Sleeper league. Paste the league's link, or its number.");
      return;
    }
    setBusy(true);
    setProblem(null);
    const answer = await leagueTeams(props.api, league);
    setBusy(false);
    if (!answer.ok) {
      setProblem(answer.message);
      return;
    }
    setTeams(answer.value);
    setTeam(null);
    props.onChoose(league, null);
  };
  return (
    <div class="otp-league">
      <label>
        Sleeper league link or number
        <input
          value={link}
          onInput={(e) => setLink(e.currentTarget.value)}
          inputMode="url"
          placeholder="https://sleeper.com/leagues/…"
          autocomplete="off"
          spellcheck={false}
        />
        <small>
          Your leaguemates' past drafts make each computer team draft like them. An auction league
          practices as an auction.
        </small>
      </label>
      <button type="button" class="otp-secondary" disabled={busy} onClick={() => void find()}>
        {busy ? "Reading the league…" : "Find my league's teams"}
      </button>
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
      {teams === null ? null : (
        <Choice
          label="Which team is yours?"
          value={team ?? ""}
          options={[["", "Choose your team"], ...teams.map((t) => [t.teamId, t.name] as const)]}
          onChange={(chosen) => {
            setTeam(chosen === "" ? null : chosen);
            props.onChoose(leagueIdFromInput(link), chosen === "" ? null : chosen);
          }}
        />
      )}
    </div>
  );
}

/** The ESPN leagues the extension sent: private leagues can only be read with the
 * person's own ESPN login, which only their browser has. */
function EspnFields(props: {
  readonly api: Client;
  readonly chosen: string | null;
  readonly onChoose: (league: string | null) => void;
}): JSX.Element {
  const [leagues, setLeagues] = useState<readonly EspnLeague[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const { api, onChoose } = props;
  useEffect(() => {
    let live = true;
    setProblem(null);
    void espnLeagues(api).then((answer) => {
      if (!live) return;
      if (!answer.ok) {
        setProblem(answer.message);
        return;
      }
      setLeagues(answer.value);
      onChoose(answer.value[0]?.leagueId ?? null);
    });
    return () => {
      live = false;
    };
  }, [api, onChoose]);
  if (problem !== null) {
    return (
      <div class="otd-problem" role="alert">
        {problem}
      </div>
    );
  }
  if (leagues === null) return <p class="otp-note">Looking for your ESPN leagues…</p>;
  if (leagues.length === 0) {
    return (
      <p class="otp-note">
        No ESPN league yet. Open your league on fantasy.espn.com in the browser where the OnTheClock
        extension is on. It sends the league's settings and teams here (not your login). Then come
        back and choose it.
      </p>
    );
  }
  return (
    <Choice
      label="Which ESPN league?"
      value={props.chosen ?? ""}
      options={leagues.map(
        (l) =>
          [
            l.leagueId,
            `${l.name} (${l.teams} teams, ${l.draftType}${l.yourTeam === null ? "" : `, you: ${l.yourTeam}`})`,
          ] as const,
      )}
      onChange={(league) => onChoose(league === "" ? null : league)}
    />
  );
}

function bodyFor(
  mode: Mode,
  settings: PracticeSettings,
  league: { league: string | null; team: string | null },
  espn: string | null,
): PracticeSettings {
  if (mode === "settings") return settings;
  if (mode === "espn") return { ...DEFAULT_SETTINGS, espnLeague: espn ?? "" };
  return { ...DEFAULT_SETTINGS, sleeperLeague: league.league ?? "", team: league.team ?? "" };
}

/** The league a practice draft is for, in the Get ready list's words (null: none). */
function leagueOf(mode: Mode, sleeper: string | null, espn: string | null): string | null {
  const id = mode === "espn" ? espn : mode === "league" ? sleeper : null;
  if (id === null || !/^\d{1,25}$/.test(id)) return null;
  return `${mode === "espn" ? "espn" : "sleeper"}:${id}`;
}

export function SetupForm(props: {
  readonly api: Client;
  /** `league` is the league it was started for (`espn:123`, `sleeper:456`), if any. */
  readonly onStarted: (draft: PracticeState, league: string | null) => void;
}): JSX.Element {
  const [mode, setMode] = useState<Mode>("settings");
  const [settings, setSettings] = useState<PracticeSettings>(DEFAULT_SETTINGS);
  const [league, setLeague] = useState<{ league: string | null; team: string | null }>({
    league: null,
    team: null,
  });
  const [espn, setEspn] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A message from before a new key no longer holds.
  useEffect(() => setProblem(null), [props.api]);
  const ready =
    mode === "settings" ||
    (mode === "espn" ? espn !== null : league.league !== null && league.team !== null);
  const start = async (): Promise<void> => {
    setBusy(true);
    setProblem(null);
    const answer = await startPractice(props.api, bodyFor(mode, settings, league, espn));
    setBusy(false);
    if (answer.ok) props.onStarted(answer.value, leagueOf(mode, league.league, espn));
    else setProblem(answer.message);
  };
  return (
    <form
      class="otd-setup otp-setup"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (ready && !busy) void start();
      }}
    >
      <p>
        Draft a whole league from your phone or computer, snake or auction. The other teams draft
        the way our pick model expects people to (in an auction, they bid the way real rooms pay),
        and the panel helps you just as it does live.
      </p>
      <div class="otp-modes ot-seg" role="radiogroup" aria-label="League">
        {MODES.map(([m, label]) => (
          <button
            type="button"
            key={m}
            role="radio"
            aria-checked={mode === m}
            class={mode === m ? "otp-mode otp-on" : "otp-mode"}
            onClick={() => setMode(m)}
          >
            {label}
          </button>
        ))}
      </div>
      {mode === "settings" ? (
        <>
          <KindFields settings={settings} onChange={setSettings} />
          <SettingsFields settings={settings} onChange={setSettings} />
        </>
      ) : mode === "league" ? (
        <LeagueFields api={props.api} onChoose={(l, team) => setLeague({ league: l, team })} />
      ) : (
        <EspnFields api={props.api} chosen={espn} onChoose={setEspn} />
      )}
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
      <button type="submit" disabled={!ready || busy}>
        {busy ? "The other teams are drafting…" : "Start the practice draft"}
      </button>
    </form>
  );
}
