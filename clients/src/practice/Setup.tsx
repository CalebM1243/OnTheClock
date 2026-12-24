/** The practice page's first screen: the league to practice in. */
import type { JSX } from "preact";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import { IDP_NOTICE } from "../core/idp";
import { currentPath, googleStartHref, useAccountProbe } from "../site/account-probe";
import type { LeagueSetup } from "../site/league-setup";
import { GetExtension } from "../ui/GetExtension";

import { fitNotes, settingsFromSetup } from "./fit";

import {
  clearKept,
  loadKept,
  saveKept,
  tabStore,
  type KeptForm,
  type KeptStore,
} from "./kept-settings";

import {
  DEFAULT_SETTINGS,
  endHandDrafts,
  espnLeagues,
  leagueIdFromInput,
  leagueRead,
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

/** A league that starts defenders is read but not practiced: say so, offer the settings. */
function NotRated(props: { readonly onSettings: () => void }): JSX.Element {
  return (
    <div class="otp-idp" role="note">
      <p>{IDP_NOTICE}</p>
      <button type="button" class="otp-secondary" onClick={props.onSettings}>
        Practice from the settings
      </button>
    </div>
  );
}

/** The Sleeper league chosen in "Your league" (or named by the address): its teams, and
 * which one is yours. */
function LeagueFields(props: {
  readonly api: Client;
  readonly leagueId: string;
  readonly onChoose: (league: string | null, team: string | null) => void;
  /** Switches to practicing from the settings (a league that can't be practiced). */
  readonly onSettings: () => void;
}): JSX.Element {
  const { api, leagueId, onChoose } = props;
  const [teams, setTeams] = useState<readonly Team[] | null>(null);
  const [defenders, setDefenders] = useState(0);
  const [team, setTeam] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    let live = true;
    setTeams(null);
    setDefenders(0);
    setTeam(null);
    setProblem(null);
    onChoose(null, null);
    void leagueRead(api, leagueId).then((answer) => {
      if (!live) return;
      if (!answer.ok) {
        setProblem(answer.message);
        return;
      }
      setTeams(answer.value.teams);
      setDefenders(answer.value.defenders);
      onChoose(leagueId, null);
    });
    return () => {
      live = false;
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
      {teams === null && problem === null ? <p class="otp-note">Reading the league…</p> : null}
      {teams !== null && defenders > 0 ? <NotRated onSettings={props.onSettings} /> : null}
      {teams === null || defenders > 0 ? null : (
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
): PracticeSettings {
  const how = byHand ? ({ mode: "byHand" } as const) : {};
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
  readonly onSettings: () => void;
}): JSX.Element | null {
  const { place } = props;
  if (place.kind === "sleeper") {
    return (
      <LeagueFields
        api={props.api}
        leagueId={place.id}
        onChoose={props.onLeague}
        onSettings={props.onSettings}
      />
    );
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

/** The form's choices across a sign-in: what was kept before (put back once; it goes when the
 * draft starts), whether the person is signed out with Google on (then Start signs in first),
 * and the way to keep the choices, go and sign in, or drop them. The league's own settings
 * stay in "Your league", so only who makes the picks is kept here. */
function useBeforeSignIn(
  tabProp: KeptStore | null | undefined,
  api: Client,
  signIn: ((href: string) => void) | undefined,
) {
  const tab = tabProp === undefined ? tabStore() : tabProp;
  const [back] = useState(() => loadKept(tab));
  const probe = useAccountProbe();
  return {
    back,
    signedOut: probe?.google === true && !probe.signedIn && api.token === "",
    keep: (form: KeptForm): void => saveKept(tab, form),
    clear: (): void => clearKept(tab),
    goSignIn: (form: KeptForm): void => {
      saveKept(tab, form);
      (signIn ?? ((href) => location.assign(href)))(googleStartHref(currentPath()));
    },
  };
}

/** What follows the form's fields: why a start was refused, the question before a by-hand
 * draft replaces kept picks, and the Start button (Sign in and start, when signed out). */
function StartFooter(props: {
  readonly api: Client;
  readonly problem: string | null;
  readonly handOpen: boolean;
  readonly onEnded: () => void;
  readonly onNo: () => void;
  readonly asking: { readonly kept: number; readonly onNo: () => void } | null;
  readonly button: {
    readonly disabled: boolean;
    readonly busy: boolean;
    readonly signedOut: boolean;
  };
}): JSX.Element {
  const { asking, button } = props;
  return (
    <>
      <StartProblem
        api={props.api}
        problem={props.problem}
        handOpen={props.handOpen}
        onEnded={props.onEnded}
        onNo={props.onNo}
      />
      {asking === null ? null : (
        <KeptConfirm kept={asking.kept} onYes={props.onEnded} onNo={asking.onNo} />
      )}
      <button type="submit" disabled={button.disabled}>
        {button.busy
          ? "The other teams are drafting…"
          : button.signedOut
            ? "Sign in and start"
            : "Start the practice draft"}
      </button>
    </>
  );
}

/** Whether a start is being sent, and why the last one was refused (cleared by a new key). */
function useStartState(api: Client) {
  const [{ problem, handOpen }, setRefused] = useState({
    problem: null as string | null,
    handOpen: false,
  });
  const [busy, setBusy] = useState(false);
  useEffect(() => setRefused({ problem: null, handOpen: false }), [api]);
  return { problem, handOpen, setRefused, busy, setBusy };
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
  /** Where the form's choices wait while the person signs in: this tab's session storage by
   * default (null: none), and where to go to sign in (the browser's address by default). */
  readonly tab?: KeptStore | null;
  readonly signIn?: (href: string) => void;
}): JSX.Element {
  const { place, withLeague, inLeague, setInLeague, league, setLeague, espn, setEspn } =
    usePlace(props);
  const signing = useBeforeSignIn(props.tab, props.api, props.signIn);
  const settings = useMemo(() => settingsFromSetup(props.setup), [props.setup]);
  const [byHand, setByHand] = useState(signing.back?.byHand ?? false);
  const { problem, handOpen, setRefused, busy, setBusy } = useStartState(props.api);
  const spotMissing = byHand && settings.slot === null;
  const ownSettings = usesOwnSettings(place, espn);
  const ready = canStart(place, league, espn, spotMissing);
  const [asking, setAsking] = useState(false);
  const kept = props.keptPicks ?? 0;
  const start = async (): Promise<void> => {
    setAsking(false);
    setBusy(true);
    setRefused({ problem: null, handOpen: false });
    const body = bodyFor(place, settings, league, espn.id, byHand);
    const answer = await startPractice(props.api, body);
    setBusy(false);
    if (answer.ok) {
      signing.clear();
      props.onStarted(answer.value, body);
      return;
    }
    // Refused for sign-in: the choice waits here for the trip to sign in and back.
    if (answer.status === 401 || answer.status === 403) signing.keep({ settings, byHand });
    setRefused({ problem: answer.message, handOpen: answer.status === 409 });
  };
  return (
    <form
      class="otd-setup otp-setup"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (!ready || busy) return;
        if (signing.signedOut) signing.goSignIn({ settings, byHand });
        else if (byHand && kept > 0 && !asking) setAsking(true);
        else void start();
      }}
    >
      <p>
        Draft a whole league from your phone or computer, snake or auction. The other teams draft
        the way our pick model expects people to (in an auction, they bid the way real rooms pay),
        and the panel helps you just as it does live.
      </p>
      {withLeague ? <InLeague inLeague={inLeague} onChange={setInLeague} /> : null}
      <WhoPicks byHand={byHand} onChange={setByHand} />
      <Where
        api={props.api}
        place={place}
        onLeague={(l, team) => setLeague({ league: l, team })}
        onEspn={setEspn}
        onSettings={() => setInLeague(false)}
      />
      {ownSettings ? <FitNote setup={props.setup} /> : null}
      {spotMissing && ownSettings ? (
        <p class="otp-note" role="status">
          Choose your draft spot in "Your league" above: by hand it is a fact about the real room.
        </p>
      ) : null}
      <StartFooter
        api={props.api}
        problem={problem}
        handOpen={handOpen}
        onEnded={() => void start()}
        onNo={() => setRefused({ problem, handOpen: false })}
        asking={asking ? { kept, onNo: () => setAsking(false) } : null}
        button={{ disabled: !ready || busy, busy, signedOut: signing.signedOut }}
      />
    </form>
  );
}
