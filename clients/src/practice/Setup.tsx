/** The practice page's first screen: the league to practice in. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { GetExtension } from "../ui/GetExtension";

import { cantCopy, type CantCopy } from "./cant-copy";
import {
  DEFAULT_SETTINGS,
  espnLeagues,
  leagueIdFromInput,
  leagueTeams,
  endHandDrafts,
  startPractice,
  type Client,
  type EspnLeague,
  type PracticeSettings,
  type PracticeState,
  type Team,
} from "./load";

/** The digits of an ESPN league's number. */
export const ESPN_ID = /^\d{1,20}$/;

/** An ESPN league the form should open on. `fromLink`: the address named it, so say so
 * when it can't be practiced; otherwise it is the "Your league" bar's and is used only
 * when it can. */
export interface WantedEspn {
  readonly id: string;
  readonly fromLink: boolean;
}

export const ESPN_NOT_KEPT =
  "Open this league on ESPN on your computer once, then it can be practiced here.";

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
  /** A first line while nothing is chosen. */
  readonly empty?: string;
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
        {props.empty === undefined ? null : (
          <option value="" disabled>
            {props.empty}
          </option>
        )}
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

/** The league's size and where in the first round the person drafts. */
function SeatFields(props: {
  readonly settings: PracticeSettings;
  readonly byHand: boolean;
  readonly onChange: (settings: PracticeSettings) => void;
}): JSX.Element {
  const s = props.settings;
  const set = (change: Partial<PracticeSettings>): void => props.onChange({ ...s, ...change });
  const slots: (readonly [number, string])[] = [
    ...(props.byHand ? [] : ([[0, "Random"]] as const)),
    ...range(1, s.teams).map((n) => [n, `Pick ${n}`] as const),
  ];
  return (
    <>
      <Choice
        label="Teams"
        value={s.teams}
        options={range(8, 16).map((n) => [n, `${n}`] as const)}
        onChange={(teams) =>
          set({
            teams,
            slot: s.slot !== null && s.slot > teams ? (props.byHand ? 1 : null) : s.slot,
          })
        }
      />
      <Choice
        label="Your draft spot"
        value={s.slot ?? (props.byHand ? 1 : 0)}
        options={slots}
        onChange={(slot) => set({ slot: slot === 0 ? null : slot })}
      />
    </>
  );
}

function SettingsFields(props: {
  readonly settings: PracticeSettings;
  readonly byHand: boolean;
  readonly onChange: (settings: PracticeSettings) => void;
}): JSX.Element {
  const s = props.settings;
  const set = (change: Partial<PracticeSettings>): void => props.onChange({ ...s, ...change });
  return (
    <div class="otp-grid">
      <SeatFields settings={s} byHand={props.byHand} onChange={props.onChange} />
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

function LinkField(props: {
  readonly value: string;
  readonly onInput: (value: string) => void;
}): JSX.Element {
  return (
    <label>
      Sleeper league link or number
      <input
        value={props.value}
        onInput={(e) => props.onInput(e.currentTarget.value)}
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
  );
}

function LeagueFields(props: {
  readonly api: Client;
  /** A league to read as soon as the form opens (from the page's address). */
  readonly initial?: string | null;
  readonly onChoose: (league: string | null, team: string | null) => void;
  /** Told when the league read can't be copied (null again for one that can). */
  readonly onCant: (cant: CantCopy | null) => void;
}): JSX.Element {
  const [cant, setCant] = useState<CantCopy | null>(null);
  const said = (next: CantCopy | null): void => {
    setCant(next);
    props.onCant(next);
  };
  const [link, setLink] = useState(props.initial ?? "");
  const [teams, setTeams] = useState<readonly Team[] | null>(null);
  const [team, setTeam] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => setProblem(null), [props.api]); // a message from before a new key
  // The offer goes when this way of practicing does.
  useEffect(() => () => props.onCant(null), []);
  const find = async (): Promise<void> => {
    const league = leagueIdFromInput(link);
    if (league === null) {
      setProblem("That is not a Sleeper league. Paste the league's link, or its number.");
      return;
    }
    setBusy(true);
    setProblem(null);
    said(null);
    const answer = await leagueTeams(props.api, league);
    setBusy(false);
    const refused = answer.ok ? null : answer.message;
    const found = cantCopy(refused, answer.ok ? answer.value.length : 0);
    said(found);
    if (!answer.ok) {
      if (found === null) setProblem(answer.message);
      else setTeams(null);
      return;
    }
    setTeams(found === null ? answer.value : null);
    setTeam(null);
    props.onChoose(league, null);
  };
  useEffect(() => {
    if (props.initial) void find();
  }, [props.api, props.initial]);
  return (
    <div class="otp-league">
      <LinkField value={link} onInput={setLink} />
      <button type="button" class="otp-secondary" disabled={busy} onClick={() => void find()}>
        {busy ? "Reading the league…" : "Find my league's teams"}
      </button>
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
      {cant === null ? null : (
        <p class="otp-note" role="status">
          {cant.words}
        </p>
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
  readonly wanted: WantedEspn | null;
}): JSX.Element {
  const [leagues, setLeagues] = useState<readonly EspnLeague[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const { api, onChoose, wanted } = props;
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
      const found = answer.value.find((l) => l.leagueId === wanted?.id);
      // A league named in the address that isn't kept is not swapped for another one.
      onChoose(found?.leagueId ?? (wanted?.fromLink ? null : (answer.value[0]?.leagueId ?? null)));
    });
    return () => {
      live = false;
    };
  }, [api, onChoose, wanted?.id, wanted?.fromLink]);
  if (problem !== null) {
    return (
      <div class="otd-problem" role="alert">
        {problem}
      </div>
    );
  }
  if (leagues === null) return <p class="otp-note">Looking for your ESPN leagues…</p>;
  const missing =
    wanted?.fromLink === true && !leagues.some((l) => l.leagueId === wanted.id) ? (
      <p class="otp-note" role="status">
        {ESPN_NOT_KEPT}
      </p>
    ) : null;
  if (leagues.length === 0) {
    return (
      <p class="otp-note">
        {missing === null ? null : <>{ESPN_NOT_KEPT} </>}
        No ESPN league yet. Open your league on fantasy.espn.com in the browser where the Handcuff
        extension is on. It sends the league's settings and teams here (not your login). Then come
        back and choose it.
        <GetExtension />
      </p>
    );
  }
  return (
    <>
      {missing}
      <Choice
        label="Which ESPN league?"
        empty="Choose a league"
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
    </>
  );
}

interface ChosenSleeper {
  league: string | null;
  team: string | null;
}

function bodyFor(
  mode: Mode,
  settings: PracticeSettings,
  league: { league: string | null; team: string | null },
  espn: string | null,
  byHand: boolean,
  cant: CantCopy | null,
): PracticeSettings {
  const how = byHand ? ({ mode: "byHand" } as const) : {};
  if (cant !== null) {
    // By hand stays by hand, from a spot the offered size has.
    const { teams } = cant;
    return byHand
      ? {
          ...settings,
          ...how,
          teams,
          draftType: "snake",
          slot: Math.min(settings.slot ?? 1, teams),
        }
      : { ...settings, teams, slot: null };
  }
  if (mode === "settings") {
    return { ...settings, ...how, ...(byHand ? { draftType: "snake" as const } : {}) };
  }
  if (mode === "espn") return { ...DEFAULT_SETTINGS, ...how, espnLeague: espn ?? "" };
  return {
    ...DEFAULT_SETTINGS,
    ...how,
    sleeperLeague: league.league ?? "",
    team: league.team ?? "",
  };
}

/** Who makes the other teams' picks: the computer, or the person from the real room. */
function WhoPicks(props: {
  readonly byHand: boolean;
  readonly onChange: (byHand: boolean) => void;
}): JSX.Element {
  return (
    <div class="otp-who">
      <div class="otp-modes ot-seg" role="radiogroup" aria-label="Who makes the picks">
        {(
          [
            [false, "Computer teams pick"],
            [true, "I enter every pick"],
          ] as const
        ).map(([value, label]) => (
          <button
            type="button"
            key={label}
            role="radio"
            aria-checked={props.byHand === value}
            class={props.byHand === value ? "otp-mode otp-on" : "otp-mode"}
            onClick={() => props.onChange(value)}
          >
            {label}
          </button>
        ))}
      </div>
      {props.byHand ? (
        <p class="otp-note">
          The backup for a draft room the page can't read, or a draft held in person. You type each
          team's pick as it happens; the panel gives its advice on the board you make. Snake drafts
          only.
        </p>
      ) : null}
    </div>
  );
}

function SetupBody(props: {
  readonly api: Client;
  readonly mode: Mode;
  readonly onMode: (mode: Mode) => void;
  readonly byHand: boolean;
  readonly onByHand: (byHand: boolean) => void;
  readonly settings: PracticeSettings;
  readonly onSettings: (settings: PracticeSettings) => void;
  readonly espn: string | null;
  readonly onEspn: (league: string | null) => void;
  readonly onLeague: (league: string | null, team: string | null) => void;
  readonly onCant: (cant: CantCopy | null) => void;
  readonly initialLeague: string | null;
  readonly wantedEspn: WantedEspn | null;
}): JSX.Element {
  const { mode, byHand, settings } = props;
  return (
    <>
      <div class="otp-modes ot-seg" role="radiogroup" aria-label="League">
        {MODES.map(([m, label]) => (
          <button
            type="button"
            key={m}
            role="radio"
            aria-checked={mode === m}
            class={mode === m ? "otp-mode otp-on" : "otp-mode"}
            onClick={() => props.onMode(m)}
          >
            {label}
          </button>
        ))}
      </div>
      <WhoPicks byHand={byHand} onChange={props.onByHand} />
      {mode === "settings" ? (
        <>
          {byHand ? null : <KindFields settings={settings} onChange={props.onSettings} />}
          <SettingsFields settings={settings} byHand={byHand} onChange={props.onSettings} />
        </>
      ) : mode === "league" ? (
        <LeagueFields
          api={props.api}
          initial={props.initialLeague}
          onChoose={props.onLeague}
          onCant={props.onCant}
        />
      ) : (
        <EspnFields
          api={props.api}
          chosen={props.espn}
          onChoose={props.onEspn}
          wanted={props.wantedEspn}
        />
      )}
    </>
  );
}

/** Asked before a new by-hand draft replaces the picks this browser kept. */
function KeptConfirm(props: {
  readonly kept: number;
  readonly onYes: () => void;
  readonly onNo: () => void;
}): JSX.Element {
  const { kept } = props;
  return (
    <div class="otp-confirm" role="group" aria-label="Replace the kept picks">
      <span>
        Your {kept} kept {kept === 1 ? "pick" : "picks"} of an unfinished draft will be dropped.
        Start a new draft anyway?
      </span>
      <button type="button" class="otp-secondary" onClick={props.onYes}>
        Yes, start a new draft
      </button>
      <button type="button" class="otp-secondary" onClick={props.onNo}>
        Keep them
      </button>
    </div>
  );
}

interface TouchHandlers {
  readonly onInput: () => void;
  readonly onChange: () => void;
  readonly onClick: () => void;
}

/** The mode the form is on: a league in the address opens its own; the bar's ESPN league
 * opens "ESPN league" once it is known to be kept (unless a mode was already picked). */
function useStartMode(
  api: Client,
  sleeperNamed: boolean,
  wanted: WantedEspn | null,
): readonly [Mode, (next: Mode) => void, TouchHandlers] {
  const [mode, setModeNow] = useState<Mode>(
    sleeperNamed ? "league" : wanted?.fromLink === true ? "espn" : "settings",
  );
  const picked = useRef(false);
  useEffect(() => {
    if (wanted === null || wanted.fromLink) return undefined;
    let live = true;
    void espnLeagues(api).then((answer) => {
      if (
        live &&
        !picked.current &&
        answer.ok &&
        answer.value.some((l) => l.leagueId === wanted.id)
      ) {
        setModeNow("espn");
      }
    });
    return () => {
      live = false;
    };
  }, [api, wanted?.id, wanted?.fromLink]);
  const touched = (): void => {
    picked.current = true;
  };
  return [
    mode,
    (next) => {
      picked.current = true;
      setModeNow(next);
    },
    // Any change to the form (a field, who picks, Start) means someone is filling it in.
    { onInput: touched, onChange: touched, onClick: touched },
  ];
}

/** A start the server refused because drafts entered by hand fill this account's places: end
 * them from here, after asking (it can't be undone). */
function HandOpenOffer(props: {
  readonly api: Client;
  readonly onEnded: () => void;
  readonly onNo: () => void;
}): JSX.Element {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const end = async (): Promise<void> => {
    setBusy(true);
    const answer = await endHandDrafts(props.api);
    setBusy(false);
    if (answer.ok) props.onEnded();
    else setProblem(answer.message);
  };
  return (
    <div class="otp-confirm" role="group" aria-label="End your by-hand drafts">
      <span>
        End the drafts you entered by hand and start this one? They close on every device. The
        browser you entered them in may still have the picks.
      </span>
      <button type="button" disabled={busy} onClick={() => void end()}>
        Yes, end them and start
      </button>
      <button type="button" onClick={props.onNo}>
        Keep them
      </button>
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
        </div>
      )}
    </div>
  );
}

/** Why a start was refused, and when drafts entered by hand are why, the way out. */
export function StartProblem(props: {
  readonly api: Client;
  readonly problem: string | null;
  readonly handOpen: boolean;
  readonly onEnded: () => void;
  readonly onNo: () => void;
}): JSX.Element | null {
  if (props.problem === null) return null;
  return (
    <>
      <div class="otd-problem" role="alert">
        {props.problem}
      </div>
      {props.handOpen ? (
        <HandOpenOffer api={props.api} onEnded={props.onEnded} onNo={props.onNo} />
      ) : null}
    </>
  );
}

function canStart(
  mode: Mode,
  byHand: boolean,
  settings: PracticeSettings,
  espn: string | null,
  league: { league: string | null; team: string | null },
): boolean {
  if (mode === "settings") return !byHand || settings.slot !== null;
  return mode === "espn" ? espn !== null : league.league !== null && league.team !== null;
}

/** Who the other teams are, under the button. */
function About(): JSX.Element {
  return (
    <p class="otp-about">
      The other teams draft the way our pick model expects people to. In an auction, they bid the
      way real rooms pay.
    </p>
  );
}

const SCORING = { ppr: "PPR", half: "half PPR", std: "standard" } as const;

function StartButton(props: {
  readonly disabled: boolean;
  readonly busy: boolean;
  readonly cant: CantCopy | null;
  readonly scoring: PracticeSettings["scoring"];
}): JSX.Element {
  const { cant } = props;
  const words = cant === null ? "Start the practice draft" : `Practice with ${cant.teams} teams`;
  return (
    <>
      {cant === null ? null : (
        <p class="otp-note">
          You can still practice with {cant.teams} teams and {SCORING[props.scoring]} scoring.
        </p>
      )}
      <button type="submit" disabled={props.disabled}>
        {props.busy ? "The other teams are drafting…" : words}
      </button>
    </>
  );
}

interface SetupFormProps {
  readonly api: Client;
  readonly onStarted: (draft: PracticeState, settings: PracticeSettings) => void;
  /** Picks this browser kept of an unfinished by-hand draft (a new by-hand draft would
   * replace them, so it asks first). */
  readonly keptPicks?: number;
  /** A league named by the page's address: opens on it and reads it. */
  readonly league?: string | null;
  /** An ESPN league to open on (see `WantedEspn`). A Sleeper league in the address wins. */
  readonly espn?: WantedEspn | null;
}

export function SetupForm(props: SetupFormProps): JSX.Element {
  const named = props.league ? leagueIdFromInput(props.league) : null;
  const wantedEspn = named === null ? (props.espn ?? null) : null;
  const [mode, setMode, touched] = useStartMode(props.api, named !== null, wantedEspn);
  const [settings, setSettings] = useState<PracticeSettings>(DEFAULT_SETTINGS);
  const [league, setLeague] = useState<ChosenSleeper>({ league: null, team: null });
  const [espn, setEspn] = useState<string | null>(null);
  const [byHand, setByHand] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A message from before a new key no longer holds.
  useEffect(() => setProblem(null), [props.api]);
  const [refused, setCant] = useState<CantCopy | null>(null);
  const cant = mode === "league" ? refused : null;
  const ready = cant !== null || canStart(mode, byHand, settings, espn, league);
  const [asking, setAsking] = useState(false),
    [handOpen, setHandOpen] = useState(false);
  const kept = props.keptPicks ?? 0;
  const start = async (): Promise<void> => {
    setAsking(false);
    setBusy(true);
    setProblem(null);
    const body = bodyFor(mode, settings, league, espn, byHand, cant);
    const answer = await startPractice(props.api, body);
    setBusy(false);
    if (answer.ok) props.onStarted(answer.value, body);
    else {
      setProblem(answer.message);
      setHandOpen(answer.status === 409);
    }
  };
  return (
    <form
      class="otd-setup otp-setup"
      noValidate
      {...touched}
      onSubmit={(event) => {
        event.preventDefault();
        if (!ready || busy) return;
        if (byHand && kept > 0 && !asking) setAsking(true);
        else void start();
      }}
    >
      <SetupBody
        api={props.api}
        mode={mode}
        onMode={setMode}
        byHand={byHand}
        onByHand={(hand) => {
          setByHand(hand);
          // By hand the draft spot is a fact about the real room, not a draw.
          if (hand && settings.slot === null) setSettings({ ...settings, slot: 1 });
        }}
        settings={settings}
        onSettings={setSettings}
        espn={espn}
        onEspn={setEspn}
        onLeague={(l, team) => setLeague({ league: l, team })}
        onCant={setCant}
        initialLeague={named}
        wantedEspn={wantedEspn}
      />
      <StartProblem
        api={props.api}
        problem={problem}
        handOpen={handOpen}
        onEnded={() => void start()}
        onNo={() => setHandOpen(false)}
      />
      {asking ? (
        <KeptConfirm kept={kept} onYes={() => void start()} onNo={() => setAsking(false)} />
      ) : null}
      <StartButton disabled={!ready || busy} busy={busy} cant={cant} scoring={settings.scoring} />
      <About />
    </form>
  );
}
