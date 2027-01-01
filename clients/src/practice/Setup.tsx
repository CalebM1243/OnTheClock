/** The practice page's first screen: the league to practice in. */
import { browserStore } from "../site/browser-store";
import { forgetAccountMark } from "../site/signed-in-note";
import { Loading } from "../league/Loading";
import { Problem } from "../site/Problem";
import type { ComponentChildren, JSX } from "preact";
import { useCallback, useEffect, useMemo, useRef, useState } from "preact/hooks";

import { currentPath, googleStartHref, useAccountProbe } from "../site/account-probe";
import { MOST, FEWEST } from "../site/can-practice";
import { isDynasty } from "../site/league-kind";
import { scoringWords, type LeagueSetup } from "../site/league-setup";
import { About } from "../site/About";
import { BrowserFirst } from "../ui/BrowserFirst";
import { GetExtension } from "../ui/GetExtension";

import type { TextStore } from "../dashboard/remembered";
import { cantCopy, offeredDraft, type CantCopy } from "./cant-copy";
import { ClockFields } from "./ClockFields";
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
  lastSeasonLeagues,
  leagueIdFromInput,
  leagueRead,
  startPractice,
  type Client,
  type EspnLeague,
  type PracticeSettings,
  type PracticeState,
  type Team,
} from "./load";
import { teamOf } from "./team-of";
import { lastSeasonLine } from "../site/last-season";
import type { KeptPlayer } from "./load";
import { KeptPlayers, type KeptLeague } from "./Kept";
import { useFromKeepers, useTypedKept, withKept } from "./kept-typed";

import { drillKind, gradesBySpot, type PastDraft } from "./past-list";
import {
  StartRound,
  typedRounds,
  useFilling,
  withStart,
  type EarlyHand,
  type StartRoundAt,
} from "./start-round";
import { NO_SPOT, useSpot, type SpotOffer, type SpotRoom } from "./Spot";
import { SpotButtons } from "./SpotButtons";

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
  /** Start was pressed and this is what is missing. */
  readonly invalid?: boolean;
  /** A first line while nothing is chosen. */
  readonly empty?: string;
}): JSX.Element {
  return (
    <label>
      {props.label}
      <select
        aria-invalid={props.invalid}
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

/** What was read of a Sleeper league. */
interface SleeperRead {
  readonly id: string | null;
  readonly teams: readonly Team[] | null;
  readonly team: string | null;
  readonly problem: string | null;
  /** The server won't copy it because it is a dynasty league. */
  readonly dynasty: boolean;
  /** Its starting spots for individual defenders: a practice draft has none (#1126). */
  readonly defenders: number;
  readonly kept: readonly KeptPlayer[];
  readonly rounds: number;
  readonly keeperLeague: boolean;
  /** The league's own time for a pick. */
  readonly pickSeconds: number | null;
  /** Turned away: the sign-in under the form is the one next step. */
  readonly locked: boolean;
}
const unread = (id: string | null): SleeperRead => ({
  id,
  teams: null,
  team: null,
  problem: null,
  dynasty: false,
  defenders: 0,
  kept: [],
  rounds: 0,
  keeperLeague: false,
  pickSeconds: null,
  locked: false,
});

/** The Sleeper league chosen in "Your league" (or named by the address; null: none): its
 * teams, and which one is yours. */
function useSleeperLeague(api: Client, leagueId: string | null, user: string | null) {
  const [read, setRead] = useState(() => unread(leagueId));
  const [tries, setTries] = useState(0);
  useEffect(() => {
    let live = true;
    setRead(unread(leagueId));
    if (leagueId === null) return;
    void leagueRead(api, leagueId).then((answer) => {
      if (!live) return;
      if (!answer.ok) {
        const locked = answer.status === 401 || answer.status === 403;
        const problem = locked ? null : answer.message;
        setRead({ ...unread(leagueId), locked, problem, dynasty: answer.code === "dynasty" });
        return;
      }
      const { teams, ...rest } = answer.value;
      const team = teamOf(teams, user);
      // The person's own team stands first.
      const own = [...teams].sort((a, b) => Number(b.teamId === team) - Number(a.teamId === team));
      setRead({ ...unread(leagueId), ...rest, teams: own, team });
    });
    return () => {
      live = false;
    };
  }, [api, leagueId, user, tries]);
  return {
    // Never another league's teams, even for the one draw before the new read starts.
    ...(read.id === leagueId ? read : unread(leagueId)),
    choose: (team: string | null): void => setRead((now) => ({ ...now, team })),
    retry: (): void => setTries((n) => n + 1),
  };
}

/** Which of the extension's ESPN leagues is the wanted one; `checked` once ESPN's list was read. */
interface Found {
  readonly id: string | null;
  readonly checked: boolean;
  /** The league as ESPN has it, when it was found. */
  readonly league?: EspnLeague;
}
const UNCHECKED: Found = { id: null, checked: false };

/** What was found of the wanted ESPN league (null: none is wanted). It counts for that very
 * league: nothing of one looked at before is said of the next. */
function useFound(wanted: string | null) {
  const [found, setFound] = useState({ wanted, espn: UNCHECKED });
  const setEspn = useCallback((espn: Found) => setFound({ wanted, espn }), [wanted]);
  return { espn: found.wanted === wanted ? found.espn : UNCHECKED, setEspn };
}

/** What the extension sent about the ESPN league chosen in "Your league": it is practiced
 * in when it was sent, and otherwise (not from the address) its settings are. */
function EspnFields(props: {
  readonly api: Client;
  readonly wanted: WantedEspn;
  readonly onFound: (found: Found) => void;
}): JSX.Element | null {
  const [leagues, setLeagues] = useState<readonly EspnLeague[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const { api, onFound, wanted } = props;
  useEffect(() => {
    let live = true;
    setProblem(null);
    setLeagues(null);
    onFound(UNCHECKED);
    void espnLeagues(api).then(async (sent) => {
      const missing = sent.ok && !sent.value.some((l) => l.leagueId === wanted.id);
      const answer = missing
        ? { ...sent, value: [...sent.value, ...(await lastSeasonLeagues(api))] }
        : sent;
      if (!live) return;
      if (!answer.ok) {
        setProblem(answer.message);
        // Not told which leagues were sent: practice with its settings (not from a link).
        onFound({ id: null, checked: true });
        return;
      }
      setLeagues(answer.value);
      // A league that was not sent is not swapped for another one.
      const league = answer.value.find((l) => l.leagueId === wanted.id);
      onFound(
        league === undefined
          ? { id: null, checked: true }
          : { id: league.leagueId, checked: true, league },
      );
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
  // A league that was found is named by the card above.
  const found = leagues.find((l) => l.leagueId === wanted.id);
  if (found !== undefined) {
    return found.lastSeason ? (
      <p class="otp-note">{lastSeasonLine(Date.now() - (found.readAgeSeconds ?? 0) * 1000)}</p>
    ) : null;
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
  readonly league: string | null;
  readonly team: string | null;
  /** How many teams it has (0: not read yet). */
  readonly teams: number;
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

/** The draft whose spot can be chosen for this practice, or null when there is no choice: an
 * auction has no spots (by hand the spot is only which team is yours). By hand a league's own order names
 * the spot, so it is only shown, and only where "Your league" knows it. A Sleeper league named
 * only by the address has not said which kind it is, so it keeps its own spot. */
function spotRoom(
  place: Place,
  setup: LeagueSetup,
  league: ChosenSleeper,
  espn: Found,
  byHand: boolean,
): SpotRoom | null {
  if (usesOwnSettings(place, espn)) {
    return setup.auction && !byHand ? null : { teams: setup.teams, inLeague: false, byHand };
  }
  if (byHand) {
    const room = spotRoom(place, setup, league, espn, false);
    return room !== null && ownLeague(place, setup).same && setup.slot > 0
      ? { ...room, byHand, fixed: true }
      : null;
  }
  if (place.kind === "sleeper") {
    const known = setup.source.kind === "sleeper" && setup.source.id === place.id;
    return known && !setup.auction && league.teams > 0
      ? { teams: league.teams, inLeague: true, linear: setup.linear }
      : null;
  }
  return espn.league?.draftType === "snake" ? { teams: espn.league.teams, inLeague: true } : null;
}

/** What to start with. `spot`: the one chosen above Start, null for none; undefined when there
 * was no choice (then the saved settings say). */
function bodyFor(
  place: Place,
  settings: PracticeSettings,
  league: ChosenSleeper,
  espn: string | null,
  byHand: boolean,
  spot: number | null | undefined,
): PracticeSettings {
  const how = byHand ? ({ mode: "byHand" } as const) : {};
  const from = spot === undefined ? {} : { slot: spot };
  const own = {
    ...settings,
    ...how,
    ...from,
  };
  if (place.kind === "espn") {
    return espn === null ? own : { ...DEFAULT_SETTINGS, ...how, ...from, espnLeague: espn };
  }
  if (place.kind === "sleeper") {
    return {
      ...DEFAULT_SETTINGS,
      ...how,
      ...from,
      sleeperLeague: league.league ?? "",
      team: league.team ?? "",
    };
  }
  return own;
}

/** What is known of the kept players of the league practiced, and its own key. */
function keptOf(
  place: Place,
  sleeper: Pick<SleeperRead, "kept" | "teams" | "team" | "rounds" | "keeperLeague">,
  espn: Found,
): KeptLeague {
  if (place.kind === "sleeper") {
    const { kept, rounds, keeperLeague } = sleeper;
    return { kept, teams: sleeper.teams ?? [], mine: sleeper.team, rounds, keeperLeague };
  }
  const league = place.kind === "espn" ? espn.league : undefined;
  // A server from before the list says nothing of them.
  return {
    kept: league?.kept ?? [],
    teams: league?.keptTeams ?? [],
    mine: league?.yourTeamId ?? null,
    rounds: league?.rounds ?? 0,
    keeperLeague: league?.keeperLeague ?? false,
  };
}

/** The league whose typed kept players these are (null: no league). */
function typedKey(place: Place, espn: Found): string | null {
  if (place.kind === "sleeper") return `sleeper:${place.id}`;
  return place.kind === "espn" && espn.id !== null ? `espn:${espn.id}` : null;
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

const BY_HAND = "You type each pick, or in an auction each sale, as it happens.";

/** Who makes the other teams' picks: the computer, or the person from the real room. */
function WhoPicks(props: {
  readonly byHand: boolean;
  readonly onChange: (byHand: boolean) => void;
  /** Says what by hand means here (a league's card says it itself). */
  readonly note?: boolean;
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
      {props.byHand && props.note === true ? <p class="otp-note">{BY_HAND}</p> : null}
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
  /** Those kept are an auction's sales. */
  readonly sales: boolean;
  readonly onYes: () => void;
  readonly onNo: () => void;
}): JSX.Element {
  const one = props.sales ? "sale" : "pick";
  const { kept } = props;
  return (
    <div class="otp-confirm" role="group" aria-label="Replace the kept picks">
      <span>
        Your {kept} kept {kept === 1 ? one : `${one}s`} of an unfinished draft will be dropped.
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

/** One name for a place, to see when it changes. */
const placeKey = (place: Place): string =>
  place.kind === "settings"
    ? "settings"
    : `${place.kind} ${place.kind === "sleeper" ? place.id : place.wanted.id}`;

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
  const place = placeOf(props.setup, named, linkedEspn, inLeague);
  const { espn, setEspn } = useFound(place.kind === "espn" ? place.wanted.id : null);
  // Settings alone say nothing of the league's managers: there is only one thing to offer.
  const { kind } = props.setup.source;
  const withLeague = kind === "sleeper" || kind === "espn" || named !== null || linkedEspn !== null;
  return { place, named, withLeague, inLeague, setInLeague, espn, setEspn };
}

/** What a practice draft changes about the league's numbers. */
function SettingsNotes(props: { readonly setup: LeagueSetup }): JSX.Element | null {
  const notes = fitNotes(props.setup);
  return notes.length === 0 ? null : (
    <p class="otp-note" role="status">
      Practice uses {notes.join("; ")}.
    </p>
  );
}

/** Who you are in the league practiced in, as far as each way of practicing knows. */
interface InIt {
  readonly name: string;
  readonly who?: string | undefined;
  readonly teams?: number | undefined;
  readonly points: string | null;
  readonly auction: boolean;
}

function inSleeperLeague(
  own: InIt,
  league: { readonly teams: readonly Team[] | null; readonly team: string | null },
): InIt {
  const who = league.teams?.find((t) => t.teamId === league.team)?.name;
  return { ...own, who, teams: league.teams?.length };
}

function inEspnLeague(own: InIt, league: EspnLeague | undefined): InIt {
  if (league === undefined) return own;
  return {
    name: league.name,
    who: league.yourTeam ?? undefined,
    teams: league.teams,
    points: league.scoring ? scoringWords(league.scoring) : null,
    auction: league.draftType === "auction",
  };
}

/** What "Your league" above knows of the place: everything, when it is that very league. */
function ownLeague(place: Place, setup: LeagueSetup): InIt & { readonly same: boolean } {
  const { source } = setup;
  const id = place.kind === "sleeper" ? place.id : place.kind === "espn" ? place.wanted.id : null;
  const same = id === null || (source.kind === place.kind && "id" in source && source.id === id);
  const kept = same && source.kind !== "typed" ? source.name : undefined;
  const read = same && setup.settingsRead && setup.scoringChecked;
  return {
    same,
    name: kept ?? "Your league",
    teams: setup.teams,
    points: read ? scoringWords(setup.scoring) : null,
    auction: same && setup.auction,
  };
}

/** Whether the strip over the form names the very league practiced. */
export function namedAbove(place: Place, setup: LeagueSetup): boolean {
  const { source } = setup;
  return source.kind !== "typed" && source.name !== undefined && ownLeague(place, setup).same;
}

/** The card over a league's practice: its name, and one line of who you are in it. */
export function cardWords(
  place: Place,
  setup: LeagueSetup,
  league: { readonly teams: readonly Team[] | null; readonly team: string | null },
  espn: Found,
) {
  const { same, ...own } = ownLeague(place, setup);
  const it =
    place.kind === "sleeper"
      ? inSleeperLeague(own, league)
      : place.kind === "espn"
        ? inEspnLeague(own, espn.league)
        : own;
  const count = it.teams === undefined ? null : `${it.teams} teams`;
  const facts = [count, it.points, it.auction ? "auction" : null]
    .filter((part) => part !== null)
    .join(", ");
  return {
    title: it.name,
    line: it.who === undefined ? facts : `You draft as ${it.who}, ${facts}`,
    // The address named a league that isn't the one in "Your league".
    fromLink: !same,
    // An address's Sleeper league hasn't said which kind it is, so it is told either way.
    auctionNote: it.auction || (place.kind === "sleeper" && !same),
  };
}

/** The fold under Start: shut, unless a choice is needed. Once open it stays open until the
 * person shuts it. */
function Change(props: { readonly needed: boolean; readonly children: ComponentChildren }) {
  const [open, setOpen] = useState(props.needed);
  useEffect(() => {
    if (props.needed) setOpen(true);
  }, [props.needed]);
  return (
    <details class="otp-change" open={open}>
      <summary
        onClick={(event) => {
          event.preventDefault();
          setOpen(!open);
        }}
      >
        Change how you practice
      </summary>
      {props.children}
    </details>
  );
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
      {props.handOpen ? (
        <>
          <div class="otd-problem" role="alert">
            {props.problem}
          </div>
          <HandOpenOffer api={props.api} onEnded={props.onEnded} onNo={props.onNo} />
        </>
      ) : (
        <Problem verb="start" what="your practice draft" message={props.problem} />
      )}
    </>
  );
}

/** The form's choices across a sign-in: what was kept before (put back once; it goes when the
 * draft starts), whether the person is signed out with Google on (then Start signs in first),
 * and the way to keep the choices, go and sign in, or drop them. The league's own settings
 * stay in "Your league", so only who makes the picks and the spot for this draft are kept. */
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
      forgetAccountMark(browserStore());
      (signIn ?? ((href) => location.assign(href)))(googleStartHref(currentPath()));
    },
  };
}

interface StartState {
  /** Something is still missing or being read: a press then points at it. */
  readonly waiting: boolean;
  readonly busy: boolean;
  readonly signedOut: boolean;
  /** What it starts, when that isn't the league as it is. */
  readonly label?: string | undefined;
  /** The early rounds are picked for the person first. */
  readonly later?: boolean;
}

/** Pale only while the other teams draft. Signed out it only signs in, which inside another
 * app Google refuses: it says so there instead (ui/BrowserFirst.tsx). */
function StartButton(props: { readonly api: Client; readonly button: StartState }): JSX.Element {
  const { button } = props;
  const filling = useFilling(props.api, button.busy && button.later === true);
  const start = (
    <button
      type="submit"
      aria-disabled={(!button.signedOut && button.busy) || undefined}
      data-busy={button.busy}
      data-waiting={button.waiting}
    >
      {button.busy
        ? (filling ?? "The other teams are drafting…")
        : button.signedOut
          ? button.waiting
            ? "Sign in"
            : "Sign in and start"
          : (button.label ?? "Start the practice draft")}
    </button>
  );
  if (!button.signedOut) return start;
  return (
    <BrowserFirst
      href={googleStartHref(currentPath())}
      anyway={
        <button type="submit" class="otd-inapp-anyway">
          Try signing in anyway
        </button>
      }
    >
      {start}
    </BrowserFirst>
  );
}

/** What follows the form's fields: why a start was refused, the question before a by-hand
 * draft replaces kept picks, and the Start button (Sign in and start, when signed out). */
function StartFooter(props: {
  readonly api: Client;
  readonly problem: string | null;
  readonly handOpen: boolean;
  readonly onEnded: () => void;
  readonly onNo: () => void;
  readonly asking: {
    readonly kept: number;
    readonly sales: boolean;
    readonly onNo: () => void;
  } | null;
  readonly button: StartState;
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
        <KeptConfirm
          kept={asking.kept}
          sales={asking.sales}
          onYes={props.onEnded}
          onNo={asking.onNo}
        />
      )}
      <StartButton api={props.api} button={button} />
    </>
  );
}

/** How long the server keeps a draft nobody touches (`idle_seconds` in its practice/drafts.py;
 * a test reads it from there). */
export const IDLE_HOURS = 3;

/** Who the other teams are and how long there is, under the button. */
function OtherTeams(): JSX.Element {
  return (
    <About label="How this works">
      <p>
        The other teams are run by the computer. They draft the way our pick model expects people
        to, and in an auction they bid the way real drafters do. You get the same help as on draft
        night.
      </p>
      <p>
        There is no time limit unless you choose a pick clock. You can leave and come back within{" "}
        {IDLE_HOURS} hours.
      </p>
    </About>
  );
}

/** Whether the draft practiced is an auction. */
function isAuction(place: Place, setup: LeagueSetup, espn: Found, own: boolean): boolean {
  return place.kind === "espn" && !own
    ? espn.league?.draftType === "auction"
    : ownLeague(place, setup).auction;
}

/** How many rounds the draft practiced has; 0 when not known. */
function draftRounds(
  place: Place,
  sleeper: Pick<SleeperRead, "rounds">,
  espn: Found,
  body: PracticeSettings,
): number {
  if (body.sleeperLeague !== undefined) return sleeper.rounds;
  if (body.espnLeague !== undefined) return espn.league?.rounds ?? 0;
  return place.kind === "sleeper" ? sleeper.rounds : typedRounds(body);
}

/** Against computer teams in a snake draft: the round it starts in. */
function LaterStart({ choices }: { readonly choices: ReturnType<typeof useChoices> }) {
  const { later, body } = choices;
  return later.late ? (
    <StartRound
      rounds={later.rounds}
      from={later.from}
      early={later.early}
      league={Boolean(body.sleeperLeague ?? body.espnLeague)}
      onFrom={later.setFrom}
      onEarly={later.setEarly}
    />
  ) : null;
}

/** The time for this draft: a snake draft against computer teams only. */
function TimeChoice(props: {
  readonly choices: ReturnType<typeof useChoices>;
  readonly setup: LeagueSetup;
  readonly storage: TextStore | undefined;
}): JSX.Element | null {
  const { storage } = props;
  const { byHand, place, espn, sleeper, cant, ownSettings } = props.choices;
  const auction = isAuction(place, props.setup, espn, ownSettings);
  if (storage === undefined || byHand || auction) return null;
  const league =
    cant !== null || ownSettings
      ? null
      : place.kind === "espn"
        ? (espn.league?.pickSeconds ?? null)
        : sleeper.pickSeconds;
  return <ClockFields storage={storage} league={league} />;
}

/** The choices under Start: the round it starts in, and the time for a pick. */
function UnderStart(props: Parameters<typeof TimeChoice>[0]): JSX.Element {
  return (
    <>
      <LaterStart choices={props.choices} />
      <TimeChoice {...props} />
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

export interface SetupFormProps {
  readonly api: Client;
  /** Where the pick clock's choice is kept; without it there is no choice of one. */
  readonly storage?: TextStore;
  /** Saves the spot chosen for a draft entered by hand in "Your league": it is the real
   * room's. (Against computer teams a spot counts for that draft only.) */
  readonly onSpotSaved?: (slot: number) => void;
  /** The league as "Your league" has it: the settings practiced with, and the league
   * practiced in. */
  readonly setup: LeagueSetup;
  readonly onStarted: (draft: PracticeState, settings: PracticeSettings) => void;
  /** Picks this browser kept of an unfinished by-hand draft (a new by-hand draft would
   * replace them, so it asks first). */
  readonly keptPicks?: number;
  /** Those kept are an auction's sales. */
  readonly keptSales?: boolean;
  /** A league named by the page's address: practiced in for this visit. */
  readonly league?: string | null;
  /** An ESPN league named by the address (digits): practiced in for this visit. A Sleeper
   * league in the address wins. */
  readonly espn?: string | null;
  /** The person's Sleeper username, when a page was told it. */
  readonly user?: string | null;
  /** Where the form's choices wait while the person signs in: this tab's session storage by
   * default (null: none), and where to go to sign in (the browser's address by default). */
  readonly tab?: KeptStore | null;
  readonly signIn?: (href: string) => void;
  /** The finished practice drafts this browser keeps: a spot's last grade is shown by it. */
  readonly past?: readonly PastDraft[];
  /** Told what spot can be chosen, and which is (null: no choice), for the drawn board. */
  readonly onSpot?: (offer: SpotOffer | null) => void;
}

/** Whether this browser has been told the league is a dynasty one. */
function knownDynasty(key: string): boolean {
  return isDynasty(browserStore(), key);
}

/** Why the chosen league can't be copied, or null (#1566). */
function cantCopyHere(
  place: Place,
  setup: LeagueSetup,
  sleeper: Pick<SleeperRead, "dynasty" | "teams" | "defenders">,
  espn: Found,
): CantCopy | null {
  if (place.kind === "sleeper") {
    const own = ownLeague(place, setup).same && setup.settingsRead ? setup.teams : undefined;
    // The list shows a size outside what practice takes (under 4 is a failed read).
    const listed = sleeper.teams?.length ?? 0;
    const odd = listed > MOST || (listed >= 4 && listed < FEWEST);
    const dynasty = sleeper.dynasty || knownDynasty(place.id);
    const size = odd ? listed : own;
    // Defenders: the offered draft is the league's own size, read or saved.
    const known = sleeper.defenders > 0 ? (size ?? (listed || undefined)) : size;
    return cantCopy(dynasty, known, own, sleeper.defenders);
  }
  return place.kind === "espn" ? cantCopy(false, espn.league?.teams, undefined) : null;
}

/** The spots to choose from: the league's, or the offered draft's when it can't be copied. */
function roomFor(
  cant: CantCopy | null,
  byHand: boolean,
  league: () => SpotRoom | null,
): SpotRoom | null {
  if (cant === null) return league();
  return { teams: cant.teams, inLeague: false, byHand };
}

/** The draft spot of this practice: what there is to choose from, and what is chosen. */
function useSpotChoice(
  props: SetupFormProps,
  where: {
    readonly place: Place;
    readonly espn: Found;
    readonly sleeper: SleeperRead;
    readonly league: ChosenSleeper;
    readonly byHand: boolean;
    /** What was chosen before a trip to sign in. */
    readonly back: number | null;
  },
) {
  const { setup } = props;
  const { place, espn, sleeper, league, byHand } = where;
  // A league that can't be copied has the spots of the draft offered in its place.
  const cant = cantCopyHere(place, setup, sleeper, espn);
  const room = roomFor(cant, byHand, () => spotRoom(place, setup, league, espn, byHand));
  // "Your league" keeps its own spot: it says nothing of another league a link named.
  const saved = ownLeague(place, setup).same ? setup.slot : NO_SPOT;
  const spot = useSpot({
    room,
    saved,
    // Trying a spot against computer teams says nothing of the real room's.
    where: `${placeKey(place)}${byHand ? " by hand" : ""}`,
    back: where.back,
    onOffer: props.onSpot,
    // A draft offered in the league's place has another size, so not the league's spots.
    onSave: byHand && cant === null ? props.onSpotSaved : undefined,
  });
  return {
    cant,
    room,
    saved,
    spot,
    spotMissing: byHand && room !== null && spot.value === NO_SPOT,
  };
}

/** Everything chosen on the form, and the start it adds up to. */
function useChoices(props: SetupFormProps) {
  const where = usePlace(props);
  const { place, espn } = where;
  const sleeper = useSleeperLeague(
    props.api,
    place.kind === "sleeper" ? place.id : null,
    props.user ?? null,
  );
  const league: ChosenSleeper = {
    league: sleeper.teams === null ? null : sleeper.id,
    team: sleeper.team,
    teams: sleeper.teams?.length ?? 0,
  };
  const signing = useBeforeSignIn(props.tab, props.api, props.signIn);
  const settings = useMemo(() => settingsFromSetup(props.setup), [props.setup]);
  // "Enter picks by hand" on the Draft page lands here with that choice made.
  const [byHand, setByHand] = useState(
    () => signing.back?.byHand ?? globalThis.location?.hash === "#by-hand",
  );
  const [without, setWithout] = useState(false);
  const [typed, setTyped] = useTypedKept(typedKey(place, espn));
  const kept = keptOf(place, sleeper, espn);
  useFromKeepers(typedKey(place, espn), kept, setTyped);
  const { cant, room, saved, spot, spotMissing } = useSpotChoice(props, {
    place,
    espn,
    sleeper,
    league,
    byHand,
    back: signing.back?.spot ?? null,
  });
  const asked = spot.value === NO_SPOT ? null : spot.value;
  const [from, setFrom] = useState<StartRoundAt>(1);
  const [early, setEarly] = useState<EarlyHand>("advice");
  const chosen =
    cant === null
      ? withKept(
          bodyFor(
            place,
            settings,
            league,
            espn.id,
            byHand,
            room && !room.fixed ? asked : undefined,
          ),
          without,
          kept.kept.length,
          typed,
        )
      : offeredDraft({ ...settings, slot: asked }, cant.teams, byHand);
  const rounds = draftRounds(place, sleeper, espn, chosen);
  const late = !byHand && !isAuction(place, props.setup, espn, usesOwnSettings(place, espn));
  const body = late ? withStart(chosen, from, early, rounds) : chosen;
  const form: KeptForm = { settings, byHand, spot: spot.chosen };
  return {
    ...where,
    sleeper,
    signing,
    cant,
    byHand,
    setByHand,
    room,
    saved,
    spot,
    body,
    later: { late, rounds, from, setFrom, early, setEarly },
    without,
    setWithout,
    typed,
    setTyped,
    form,
    ownSettings: usesOwnSettings(place, espn),
    spotMissing,
    ready: cant !== null ? !spotMissing : canStart(place, league, espn, spotMissing),
  };
}

/** The draft spot, when there is a choice of one. */
function SpotField(props: {
  readonly choices: ReturnType<typeof useChoices>;
  readonly past: readonly PastDraft[];
}): JSX.Element | null {
  const { room, saved, spot, body } = props.choices;
  return room === null ? null : (
    <SpotButtons
      teams={room.teams}
      linear={room.linear}
      value={spot.value}
      grades={gradesBySpot(drillKind(body), props.past)}
      inLeague={room.inLeague}
      byHand={room.byHand}
      fixed={room.fixed}
      saved={saved}
      onChange={spot.choose}
    />
  );
}

/** What the card says of the place while it is read, and when something is in the way. */
function LeagueState(props: {
  readonly choices: ReturnType<typeof useChoices>;
  readonly api: Client;
}): JSX.Element | null {
  const { place, sleeper, setEspn } = props.choices;
  if (place.kind === "espn") {
    return <EspnFields api={props.api} wanted={place.wanted} onFound={setEspn} />;
  }
  if (place.kind !== "sleeper") return null;
  const { teams, problem, locked, retry } = sleeper;
  if (problem !== null) {
    return <Problem what="your league" message={problem} onRetry={retry} />;
  }
  return teams === null && !locked ? <Loading shape="card">Reading the league…</Loading> : null;
}

/** The fold's team list, for a Sleeper league that can be practiced in. */
function WhichTeam(props: {
  readonly teams: readonly Team[];
  readonly team: string | null;
  readonly onChoose: (team: string | null) => void;
  readonly invalid: boolean;
}): JSX.Element {
  return (
    <Choice
      invalid={props.invalid}
      label="Which team is yours?"
      value={props.team ?? ""}
      options={[["", "Choose your team"], ...props.teams.map((t) => [t.teamId, t.name] as const)]}
      onChange={(chosen) => props.onChoose(chosen === "" ? null : chosen)}
    />
  );
}

/** What is between the card's first lines and Start, for a league that can be copied. */
function Copied(props: {
  readonly choices: ReturnType<typeof useChoices>;
  readonly api: Client;
  readonly setup: LeagueSetup;
  readonly spot: JSX.Element;
  readonly words: ReturnType<typeof cardWords>;
}): JSX.Element {
  const { choices, words } = props;
  return (
    <>
      <LeagueState choices={choices} api={props.api} />
      {words.auctionNote ? (
        <p class="otp-note">An auction league practices as an auction.</p>
      ) : null}
      <KeptPlayers
        api={props.api}
        league={keptOf(choices.place, choices.sleeper, choices.espn)}
        typed={choices.typed}
        onTyped={choices.setTyped}
        without={choices.without}
        onWithout={choices.setWithout}
        byHand={choices.byHand}
      />
      {props.spot}
      {choices.byHand ? <p class="otp-note">{BY_HAND}</p> : null}
    </>
  );
}

/** The team list, and the words by it when Start was pressed without one. */
function TeamChoice(props: {
  readonly teams: readonly Team[];
  readonly sleeper: ReturnType<typeof useChoices>["sleeper"];
  readonly pointed: boolean;
}): JSX.Element {
  return (
    <div data-choose="team">
      <WhichTeam
        teams={props.teams}
        team={props.sleeper.team}
        onChoose={props.sleeper.choose}
        invalid={props.pointed}
      />
      {props.pointed ? (
        <p class="otd-problem" role="alert">
          Choose your team first
        </p>
      ) : null}
    </div>
  );
}

/** A team not known when first read: its choice sits on the card, and stays there once made. */
function useOnCard(noTeam: boolean): boolean {
  const [wasUnknown, setWasUnknown] = useState(false);
  useEffect(() => {
    if (noTeam) setWasUnknown(true);
  }, [noTeam]);
  return noTeam || wasUnknown;
}

/** Goes to what Start was pressed without. */
function goToMissing(form: HTMLFormElement, choices: ReturnType<typeof useChoices>): void {
  const team = form.querySelector<HTMLElement>('[data-choose="team"] select');
  const missing =
    team !== null && choices.sleeper.team === null
      ? team
      : choices.spotMissing
        ? form.querySelector<HTMLElement>(".otp-spots input")
        : null;
  missing?.focus({ preventScroll: true });
  missing?.scrollIntoView?.({ block: "center" });
}

/** What Start says when it isn't the usual words. */
const startWords = (cant: CantCopy | null, spotMissing: boolean): string | undefined =>
  spotMissing
    ? "Choose your draft spot"
    : cant === null
      ? undefined
      : `Practice with your scoring and ${cant.teams} teams`;

/** The Sleeper teams to choose from (null: not a league that lists them). */
function listedTeams(choices: ReturnType<typeof useChoices>): readonly Team[] | null {
  const { cant, place, sleeper } = choices;
  return cant === null && place.kind === "sleeper" ? sleeper.teams : null;
}

function LikeLeaguemates(): JSX.Element {
  return (
    <p class="otp-note">
      The other teams draft like your leaguemates where we know their past drafts, and like average
      managers where we don't.
    </p>
  );
}

/** A league's practice on one card, Start and all; the other choices are folded under it. */
function LeagueForm(props: {
  readonly choices: ReturnType<typeof useChoices>;
  readonly api: Client;
  readonly setup: LeagueSetup;
  readonly spot: JSX.Element;
  readonly footer: JSX.Element;
  /** Start was pressed without a team. */
  readonly pointed: boolean;
}): JSX.Element {
  const { choices } = props;
  const { cant } = choices;
  const { place, sleeper, espn, byHand } = choices;
  const words = cardWords(place, props.setup, sleeper, espn);
  const teams = listedTeams(choices);
  const noTeam = teams !== null && sleeper.team === null;
  const which =
    teams === null ? null : (
      <TeamChoice teams={teams} sleeper={sleeper} pointed={props.pointed && noTeam} />
    );
  const onCard = useOnCard(noTeam);
  return (
    <>
      <div class="ots-card otp-go">
        {/* The "Your league" strip over the card already names it. */}
        <h2 class={namedAbove(place, props.setup) ? "ot-sr" : undefined}>{words.title}</h2>
        {words.line === "" ? null : <p class="otp-go-line">{words.line}</p>}
        {words.fromLink ? <p>From your link.</p> : null}
        {cant === null ? (
          <>
            <Copied {...props} words={words} />
            {onCard ? which : null}
          </>
        ) : (
          <>
            <p role="status">{cant.words}</p>
            {props.spot}
            {byHand ? <p class="otp-note">{BY_HAND}</p> : null}
          </>
        )}
        {props.footer}
        {byHand || choices.ownSettings || cant !== null ? null : <LikeLeaguemates />}
      </div>
      <Change needed={choices.signing.back?.byHand === true}>
        <InLeague inLeague={choices.inLeague} onChange={choices.setInLeague} />
        <WhoPicks byHand={byHand} onChange={choices.setByHand} />
        {onCard ? null : which}
      </Change>
    </>
  );
}

export function SetupForm(props: SetupFormProps): JSX.Element {
  const choices = useChoices(props);
  const { signing, byHand, body, form, ready, cant } = choices;
  const { problem, handOpen, setRefused, busy, setBusy } = useStartState(props.api);
  const [asking, setAsking] = useState(false);
  // Start was pressed while something was missing: it is marked and reached.
  const [pointed, setPointed] = useState(false);
  const held = { kept: props.keptPicks ?? 0, sales: props.keptSales === true };
  const start = async (): Promise<void> => {
    setAsking(false);
    setBusy(true);
    setRefused({ problem: null, handOpen: false });
    const answer = await startPractice(props.api, body);
    setBusy(false);
    if (answer.ok) {
      signing.clear();
      props.onStarted(answer.value, body);
      return;
    }
    // Refused for sign-in: the choice waits here for the trip to sign in and back.
    if (answer.status === 401 || answer.status === 403) signing.keep(form);
    setRefused({ problem: answer.message, handOpen: answer.status === 409 });
  };
  const spot = <SpotField choices={choices} past={props.past ?? []} />;
  const notes = choices.ownSettings ? <SettingsNotes setup={props.setup} /> : null;
  const footer = (
    <>
      {notes}
      <StartFooter
        api={props.api}
        problem={problem}
        handOpen={handOpen}
        onEnded={() => void start()}
        onNo={() => setRefused({ problem, handOpen: false })}
        asking={asking ? { ...held, onNo: () => setAsking(false) } : null}
        button={{
          waiting: !ready || busy,
          busy,
          signedOut: signing.signedOut,
          label: startWords(cant, choices.spotMissing),
          later: body.startRound !== undefined,
        }}
      />
      {/* Under Start, which stays on a phone's first screen (#1969). */}
      <UnderStart choices={choices} setup={props.setup} storage={props.storage} />
    </>
  );
  return (
    <form
      class="otd-setup otp-setup"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (signing.signedOut) signing.goSignIn(form);
        else if (busy) return;
        else if (!ready) {
          setPointed(true);
          goToMissing(event.currentTarget, choices);
        } else if (byHand && held.kept > 0 && !asking) setAsking(true);
        else void start();
      }}
    >
      {choices.withLeague ? (
        <LeagueForm
          choices={choices}
          api={props.api}
          setup={props.setup}
          spot={spot}
          footer={footer}
          pointed={pointed}
        />
      ) : (
        <>
          <WhoPicks byHand={byHand} onChange={choices.setByHand} note />
          {spot}
          {footer}
        </>
      )}
      <OtherTeams />
    </form>
  );
}
