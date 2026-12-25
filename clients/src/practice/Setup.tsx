/** The practice page's first screen: the league to practice in. */
import type { JSX } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import { useAccountProbe } from "../site/account-probe";
import type { LeagueSetup } from "../site/league-setup";
import { GetExtension } from "../ui/GetExtension";

import { cantCopy, type CantCopy } from "./cant-copy";
import { fitNotes, settingsFromSetup } from "./fit";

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

/** The Sleeper league chosen in "Your league" (or named by the address): its teams, and
 * which one is yours. */
function LeagueFields(props: {
  readonly api: Client;
  readonly leagueId: string;
  readonly onChoose: (league: string | null, team: string | null) => void;
  /** Told when the league read can't be copied (null again for one that can). */
  readonly onCant: (cant: CantCopy | null) => void;
}): JSX.Element {
  const { api, leagueId, onChoose, onCant } = props;
  const [cant, setCant] = useState<CantCopy | null>(null);
  const [teams, setTeams] = useState<readonly Team[] | null>(null);
  const [team, setTeam] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    let live = true;
    setTeams(null);
    setTeam(null);
    setProblem(null);
    setCant(null);
    onChoose(null, null);
    void leagueTeams(api, leagueId).then((answer) => {
      if (!live) return;
      const refused = answer.ok ? null : answer.message;
      const found = cantCopy(refused, answer.ok ? answer.value.length : 0);
      setCant(found);
      onCant(found);
      if (found !== null) return;
      if (!answer.ok) {
        setProblem(answer.message);
        return;
      }
      setTeams(answer.value);
      onChoose(leagueId, null);
    });
    // The offer goes with the league it was for.
    return () => {
      live = false;
      onCant(null);
    };
  }, [api, leagueId, tries]);
  return (
    <div class="otp-league">
      <p class="otp-note">
        Sleeper league {leagueId}. Your leaguemates' past drafts make each computer team draft like
        them. An auction league practices as an auction.
      </p>
      {problem === null ? null : (
        <div class="otd-problem" role="alert">
          {problem}
          <button type="button" class="otp-secondary" onClick={() => setTries(tries + 1)}>
            Try again
          </button>
        </div>
      )}
      {teams === null && problem === null && cant === null ? (
        <p class="otp-note">Reading the league…</p>
      ) : null}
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
            onChoose(leagueId, chosen === "" ? null : chosen);
          }}
        />
      )}
    </div>
  );
}

/** Which of the extension's ESPN leagues is the wanted one; `checked` once ESPN's list was read. */
interface Found {
  readonly id: string | null;
  readonly checked: boolean;
}

/** What the extension sent about the ESPN league chosen in "Your league": it is practiced
 * in when it was sent, and otherwise (not from the address) its settings are. */
function EspnFields(props: {
  readonly api: Client;
  readonly wanted: WantedEspn;
  readonly onFound: (found: Found) => void;
}): JSX.Element {
  const [leagues, setLeagues] = useState<readonly EspnLeague[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const { api, onFound, wanted } = props;
  useEffect(() => {
    let live = true;
    setProblem(null);
    setLeagues(null);
    onFound({ id: null, checked: false });
    void espnLeagues(api).then((answer) => {
      if (!live) return;
      if (!answer.ok) {
        setProblem(answer.message);
        // Not told which leagues were sent: practice with its settings (not from a link).
        onFound({ id: null, checked: true });
        return;
      }
      setLeagues(answer.value);
      // A league that was not sent is not swapped for another one.
      onFound({
        id: answer.value.find((l) => l.leagueId === wanted.id)?.leagueId ?? null,
        checked: true,
      });
    });
    return () => {
      live = false;
    };
  }, [api, onFound, wanted.id]);
  if (problem !== null) {
    return (
      <div class="otd-problem" role="alert">
        {problem}
      </div>
    );
  }
  if (leagues === null) return <p class="otp-note">Looking for your ESPN leagues…</p>;
  const found = leagues.find((l) => l.leagueId === wanted.id);
  if (found !== undefined) {
    return (
      <p class="otp-note">
        ESPN league {found.name} ({found.teams} teams, {found.draftType}
        {found.yourTeam === null ? "" : `, you: ${found.yourTeam}`}).
      </p>
    );
  }
  return (
    <p class="otp-note" role="status">
      {ESPN_NOT_KEPT}
      {wanted.fromLink ? null : <> Until then you practice with its settings.</>}
      {leagues.length === 0 ? <GetExtension /> : null}
    </p>
  );
}

interface ChosenSleeper {
  league: string | null;
  team: string | null;
}

/** Where the practice happens: a league the draft is read from, or just settings. */
type Place =
  | { readonly kind: "settings" }
  | { readonly kind: "sleeper"; readonly id: string }
  | { readonly kind: "espn"; readonly wanted: WantedEspn };

/** The place the address names, else the one "Your league" names (unless the person chose
 * its settings alone). */
export function placeOf(
  setup: LeagueSetup,
  named: string | null,
  linkedEspn: string | null,
  inLeague: boolean,
): Place {
  if (!inLeague) return { kind: "settings" };
  if (named !== null) return { kind: "sleeper", id: named };
  if (linkedEspn !== null) return { kind: "espn", wanted: { id: linkedEspn, fromLink: true } };
  const { source } = setup;
  if (source.kind === "sleeper") return { kind: "sleeper", id: source.id };
  if (source.kind === "espn" && ESPN_ID.test(source.id)) {
    return { kind: "espn", wanted: { id: source.id, fromLink: false } };
  }
  return { kind: "settings" };
}

function bodyFor(
  place: Place,
  settings: PracticeSettings,
  league: ChosenSleeper,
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
  const own = { ...settings, ...how, ...(byHand ? { draftType: "snake" as const } : {}) };
  if (place.kind === "espn") {
    return espn === null ? own : { ...DEFAULT_SETTINGS, ...how, espnLeague: espn };
  }
  if (place.kind === "sleeper") {
    return {
      ...DEFAULT_SETTINGS,
      ...how,
      sleeperLeague: league.league ?? "",
      team: league.team ?? "",
    };
  }
  return own;
}

/** Two or three short choices as real radio buttons: one Tab stop for the group, the arrow
 * keys move and choose, as in any other app. The labels are styled as a segmented control. */
function RadioChoice<T extends string | boolean>(props: {
  readonly name: string;
  readonly label: string;
  readonly value: T;
  readonly options: readonly (readonly [T, string])[];
  readonly onChange: (value: T) => void;
}): JSX.Element {
  return (
    <div class="otp-modes ot-seg" role="radiogroup" aria-label={props.label}>
      {props.options.map(([value, label]) => (
        <label key={label} class={props.value === value ? "otp-mode otp-on" : "otp-mode"}>
          <input
            type="radio"
            name={props.name}
            checked={props.value === value}
            onChange={() => props.onChange(value)}
          />
          {label}
        </label>
      ))}
    </div>
  );
}

/** Who makes the other teams' picks: the computer, or the person from the real room. */
function WhoPicks(props: {
  readonly byHand: boolean;
  readonly onChange: (byHand: boolean) => void;
}): JSX.Element {
  return (
    <div class="otp-who">
      <RadioChoice
        name="otp-who"
        label="Who makes the picks"
        value={props.byHand}
        options={[
          [false, "Computer teams pick"],
          [true, "I enter every pick"],
        ]}
        onChange={props.onChange}
      />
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

/** With a league chosen: practice in it (the other teams draft like its managers) or only
 * with its settings. */
function InLeague(props: {
  readonly inLeague: boolean;
  readonly onChange: (inLeague: boolean) => void;
}): JSX.Element {
  return (
    <RadioChoice
      name="otp-in-league"
      label="Practice with"
      value={props.inLeague}
      options={[
        [true, "This league's managers"],
        [false, "Your league's settings"],
      ]}
      onChange={props.onChange}
    />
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

/** Whether the practice uses the settings as typed: no league is chosen, or ESPN did not
 * send the chosen one (and it is not one the address named). */
function usesOwnSettings(place: Place, espn: Found): boolean {
  return (
    place.kind === "settings" ||
    (place.kind === "espn" && espn.checked && espn.id === null && !place.wanted.fromLink)
  );
}

/** Whether Start can be pressed: a league's team or ESPN's league is known, or the settings
 * are whole (by hand needs the draft spot). */
function canStart(place: Place, league: ChosenSleeper, espn: Found, spotMissing: boolean): boolean {
  if (place.kind === "sleeper") return league.league !== null && league.team !== null;
  if (usesOwnSettings(place, espn)) return !spotMissing;
  return place.kind === "espn" && espn.id !== null;
}

/** The place practiced in, and what was learned about it. */
function usePlace(props: {
  readonly setup: LeagueSetup;
  readonly league?: string | null;
  readonly espn?: string | null;
}) {
  // A league in the address is for this visit: choosing another league in the bar replaces it.
  const opened = useRef(props.setup.source);
  const sameLeague =
    opened.current.kind === props.setup.source.kind &&
    (opened.current.kind === "typed" ||
      (props.setup.source.kind !== "typed" && opened.current.id === props.setup.source.id));
  const named = sameLeague && props.league ? leagueIdFromInput(props.league) : null;
  const linkedEspn =
    sameLeague && named === null && props.espn && ESPN_ID.test(props.espn) ? props.espn : null;
  const [inLeague, setInLeague] = useState(true);
  const [league, setLeague] = useState<ChosenSleeper>({ league: null, team: null });
  const [espn, setEspn] = useState<Found>({ id: null, checked: false });
  const place = placeOf(props.setup, named, linkedEspn, inLeague);
  const withLeague = props.setup.source.kind !== "typed" || named !== null || linkedEspn !== null;
  return { place, withLeague, inLeague, setInLeague, league, setLeague, espn, setEspn };
}

/** What a practice draft changes about the league's numbers, when it does. */
function FitNote(props: { readonly setup: LeagueSetup }): JSX.Element | null {
  const notes = fitNotes(props.setup);
  return notes.length === 0 ? null : (
    <p class="otp-note" role="status">
      Practice uses {notes.join("; ")}.
    </p>
  );
}

function Where(props: {
  readonly api: Client;
  readonly place: Place;
  readonly onLeague: (league: string | null, team: string | null) => void;
  readonly onEspn: (found: Found) => void;
  readonly onCant: (cant: CantCopy | null) => void;
}): JSX.Element | null {
  const { place } = props;
  if (place.kind === "sleeper") {
    const { onLeague, onCant } = props;
    return <LeagueFields api={props.api} leagueId={place.id} onChoose={onLeague} onCant={onCant} />;
  }
  if (place.kind === "espn") {
    return <EspnFields api={props.api} wanted={place.wanted} onFound={props.onEspn} />;
  }
  return null;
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

const SCORING = { ppr: "PPR", half: "half PPR", std: "standard" } as const;

/** Who the other teams are, under the button. */
function About(): JSX.Element {
  return (
    <p class="otp-about">
      The other teams draft the way our pick model expects people to. In an auction, they bid the
      way real rooms pay.
    </p>
  );
}

/** Start, or for a league that can't be copied, what is offered in its place. Signed out
 * (with Google on) the button says what a press leads to (#1130); the league's settings are
 * saved in the browser, so they are still there after the sign-in. */
function StartButton(props: {
  readonly api: Client;
  readonly busy: boolean;
  readonly disabled: boolean;
  readonly cant: CantCopy | null;
  readonly scoring: PracticeSettings["scoring"];
}): JSX.Element {
  const probe = useAccountProbe();
  const signedOut = probe?.google === true && !probe.signedIn && props.api.token === "";
  const { cant } = props;
  const start = cant === null ? "Start the practice draft" : `Practice with ${cant.teams} teams`;
  return (
    <>
      {cant === null ? null : (
        <p class="otp-note">
          You can still practice with {cant.teams} teams and {SCORING[props.scoring]} scoring.
        </p>
      )}
      <button type="submit" disabled={props.disabled} data-busy={props.busy}>
        {props.busy ? "The other teams are drafting…" : signedOut ? "Sign in and start" : start}
      </button>
    </>
  );
}

/** By hand with no draft spot set: where to set it. */
function SpotNote(): JSX.Element {
  return (
    <p class="otp-note" role="status">
      Choose your draft spot in "Your league" above: by hand it is a fact about the real room.
    </p>
  );
}

export function SetupForm(props: {
  readonly api: Client;
  /** The league as "Your league" has it: the settings practiced with, and the league
   * practiced in. */
  readonly setup: LeagueSetup;
  readonly onStarted: (draft: PracticeState, settings: PracticeSettings) => void;
  /** Picks this browser kept of an unfinished by-hand draft (a new by-hand draft would
   * replace them, so it asks first). */
  readonly keptPicks?: number;
  /** A league named by the page's address: practiced in for this visit. */
  readonly league?: string | null;
  /** An ESPN league named by the address (digits): practiced in for this visit. A Sleeper
   * league in the address wins. */
  readonly espn?: string | null;
}): JSX.Element {
  const { place, withLeague, inLeague, setInLeague, league, setLeague, espn, setEspn } =
    usePlace(props);
  const settings = useMemo(() => settingsFromSetup(props.setup), [props.setup]);
  const [byHand, setByHand] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A message from before a new key no longer holds.
  useEffect(() => setProblem(null), [props.api]);
  const spotMissing = byHand && settings.slot === null;
  const ownSettings = usesOwnSettings(place, espn);
  const [cant, setCant] = useState<CantCopy | null>(null);
  const ready = cant !== null || canStart(place, league, espn, spotMissing);
  const [asking, setAsking] = useState(false);
  const [handOpen, setHandOpen] = useState(false);
  const kept = props.keptPicks ?? 0;
  const start = async (): Promise<void> => {
    setAsking(false);
    setBusy(true);
    setProblem(null);
    const body = bodyFor(place, settings, league, espn.id, byHand, cant);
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
      onSubmit={(event) => {
        event.preventDefault();
        if (!ready || busy) return;
        if (byHand && kept > 0 && !asking) setAsking(true);
        else void start();
      }}
    >
      {withLeague ? <InLeague inLeague={inLeague} onChange={setInLeague} /> : null}
      <WhoPicks byHand={byHand} onChange={setByHand} />
      <Where
        api={props.api}
        place={place}
        onLeague={(l, team) => setLeague({ league: l, team })}
        onEspn={setEspn}
        onCant={setCant}
      />
      {ownSettings ? <FitNote setup={props.setup} /> : null}
      {spotMissing && ownSettings ? <SpotNote /> : null}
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
      <StartButton
        api={props.api}
        busy={busy}
        disabled={!ready || busy}
        cant={cant}
        scoring={settings.scoring}
      />
      <About />
    </form>
  );
}
