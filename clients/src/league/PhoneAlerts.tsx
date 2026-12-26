/**
 * The "Phone alerts" card on the Lineup tab (docs/ALERTS.md): the steps an iPhone needs
 * first, turning this phone on and off, a test alert, and the alerts before kickoff for
 * the league shown.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { IphoneSteps } from "../site/IphoneSteps";
import { keepCarry } from "./iphone-carry";
import type { LeagueFetch, Platform } from "./load";
import {
  loadAlerts,
  LOST,
  sendAlerts,
  type Device,
  type PushBrowser,
  type Status,
} from "./phone-alerts";
import { useShort } from "./two-columns";

/**
 * While a change is saving the controls are marked busy but not `disabled`: a disabled control
 * loses keyboard focus, which throws the person back to the top of the page. A press while busy
 * is cancelled (a box stays as it was) and sends nothing.
 */
function hold(busy: boolean): {
  readonly "aria-disabled"?: "true";
  readonly onClick?: (event: Event) => void;
} {
  return busy ? { "aria-disabled": "true", onClick: (event: Event) => event.preventDefault() } : {};
}

const ALL_LABEL = "Alert me for all my leagues";
const ALL_WAIVERS_LABEL =
  "Also waiver moves: the evening before claims run, Sunday and Monday night, and before your trade deadline, in all leagues";
export const RECAP_LABEL = "Week recap";
export const RECAP_NOTE = "Tuesday, when last week's recap is ready";
export const SLEEPER_NOTE =
  "To include your Sleeper leagues, turn this on once from a Sleeper league here.";
export const LEFT_OUT = "Ten leagues is the most. Left out: ";

export interface PhoneAlertsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly browser: PushBrowser;
  /** The league shown on the tab, and whose team it is (Sleeper). */
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
}

type State =
  | { readonly kind: "loading" }
  /** Nothing to show: signed out (the tab asks for the key). */
  | { readonly kind: "hidden" }
  /** The status couldn't be read: say so, with Try again. */
  | { readonly kind: "check-failed" }
  /** This phone has a subscription but the server wouldn't say whether it keeps it. */
  | { readonly kind: "unsure"; readonly reason: string | null }
  | { readonly kind: "unavailable"; readonly reason: string }
  | { readonly kind: "install" }
  | { readonly kind: "unsupported" }
  | { readonly kind: "off"; readonly publicKey: string }
  | {
      readonly kind: "on";
      readonly device: Device;
      readonly watching: boolean;
      /** Also the Sunday waiver alert and the three late looks. */
      readonly waivers: boolean;
      /** The Tuesday recap alert for the league shown. */
      readonly recap: boolean;
      /** "Remind me before my drafts". */
      readonly drafts: boolean;
      /** "Alert me for all my leagues": on, off, or `null` when never chosen. */
      readonly all: boolean | null;
      /** With it, the waiver alerts for all of them. */
      readonly allWaivers: boolean;
      /** Found, but not watched: ten leagues is the most. */
      readonly leftOut: readonly string[];
      /** Some league other than the one shown is watched (on any platform). */
      readonly otherLeagues: boolean;
      /** Saved on the server, but the step that chooses a league isn't done (or unread). */
      readonly almost: boolean;
    };

export const BLOCKED =
  "Notifications are blocked for Handcuff. Allow them in your phone's settings, then try again.";
/** The same on a computer, where the setting is the browser's. */
export const BLOCKED_ON_A_COMPUTER = BLOCKED.replace("your phone's", "your browser's");

function blockedText(): string {
  const touch = typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches;
  return touch ? BLOCKED : BLOCKED_ON_A_COMPUTER;
}
const FAILED = "This browser couldn't turn alerts on. Try again in a moment.";
export const ESPN_NOTE =
  "ESPN alerts use your lineup from the last time the league was open on ESPN, and say when " +
  "that was. Open it after you change your lineup.";
export const SATURDAY_NOTE = "Also Saturday evening, if your Sunday lineup needs a change.";
export const CHECK_FAILED = "Couldn't check your alerts.";
export const UNSURE_PHONE = "Couldn't check whether alerts are on for this phone.";
export const UNSURE_SAVED = "Couldn't tell whether that was saved.";
export const ALMOST_UNREAD = "Couldn't check which leagues are chosen.";
export const ALMOST = "Almost done: this phone is on, but no league is chosen yet.";
export const NO_LEAGUE = "This phone can get alerts, but no league is chosen, so none will come.";
export const TEST_SENT = "Sent. It should arrive in a few seconds.";
export const SAVED = "Saved.";
export const DRAFTS_LABEL = "Remind me before my drafts";
export const DRAFTS_TOO = "Turning on all my leagues turns this on too.";

async function find(props: PhoneAlertsProps): Promise<State> {
  const { serverUrl, fetch, token, browser } = props;
  const answer = await loadAlerts(fetch, serverUrl, token);
  if (answer.kind === "problem") return { kind: "check-failed" };
  if (answer.kind !== "ok") return { kind: "hidden" };
  const { available, reason, publicKey } = answer.status;
  if (!available || publicKey === null) {
    return { kind: "unavailable", reason: reason ?? "Phone alerts are not set up." };
  }
  if (browser.ios && !browser.installed) return { kind: "install" };
  if (!browser.supported) return { kind: "unsupported" };
  const device = await browser.current(publicKey).catch(() => null);
  if (device === null) return { kind: "off", publicKey };
  // The server may have lost it (another account signed in here): say "on" only if kept.
  const problem = await sendAlerts(fetch, serverUrl, token, "devices", device);
  // A clear refusal comes with its reason; a lost call has none.
  if (problem !== null) return { kind: "unsure", reason: problem === LOST ? null : problem };
  return onState(props, device, answer.status);
}

function onState(
  props: PhoneAlertsProps,
  device: Device,
  status: Extract<Status, { kind: "ok" }>["status"],
): State {
  const { leagues, allLeagues, allWaivers, leftOut, draftReminders } = status;
  const watched = (leagues ?? []).find(
    (l) => l.platform === props.platform && l.leagueId === props.leagueId,
  );
  return {
    kind: "on",
    device,
    watching: watched !== undefined,
    waivers: watched?.waivers === true,
    recap: watched?.recap === true,
    drafts: draftReminders ?? false,
    all: allLeagues ?? null,
    allWaivers: allWaivers,
    leftOut: (leftOut ?? []).map((l) => l.name),
    otherLeagues: (leagues ?? []).some((l) => l !== watched),
    almost: false,
  };
}

/** The phone is saved on the server but what else is saved couldn't be read. */
function almost(device: Device): State {
  return {
    kind: "on",
    device,
    watching: false,
    waivers: false,
    recap: false,
    drafts: false,
    all: null,
    allWaivers: false,
    leftOut: [],
    otherLeagues: false,
    almost: true,
  };
}

/** What `/alerts/all` is sent: the switch, with the Sleeper name and the time zone. */
function allBody(props: PhoneAlertsProps, on: boolean, waivers: boolean): object {
  return {
    on,
    waivers: on && waivers,
    username: props.username ?? "",
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  };
}

/** The steps, and while they show, the league kept for the app they add. */
function InstallSteps(props: {
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  readonly withKey: boolean;
}): JSX.Element {
  const { platform, leagueId, username } = props;
  useEffect(
    () => keepCarry(document, platform, leagueId, username),
    [platform, leagueId, username],
  );
  return (
    <details class="otl-more">
      <summary>An iPhone only sends alerts to apps on your Home Screen. Do this once</summary>
      <IphoneSteps withKey={props.withKey}>
        <li>Come back to the Lineup tab and turn alerts on.</li>
      </IphoneSteps>
      <p class="otl-note">Needs iOS 16.4 or newer.</p>
    </details>
  );
}

/** What `/alerts/leagues` is sent for the league shown. */
function leagueBody(
  props: PhoneAlertsProps,
  on: boolean,
  waivers: boolean,
  recap: boolean,
): object {
  return {
    platform: props.platform,
    leagueId: props.leagueId,
    username: props.username ?? "",
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    on,
    waivers: on && waivers,
    recap: on && recap,
  };
}

/**
 * One tap is enough: someone who has chosen nothing yet gets alerts in every league.
 * Someone with leagues ticked by hand keeps exactly those until they use the switch.
 * `sent`: the switch was sent on; `problem`: what the server said when it wasn't taken.
 */
async function chooseAll(
  props: PhoneAlertsProps,
  found: {
    readonly all: boolean | null;
    readonly watching: boolean;
    readonly otherLeagues: boolean;
  },
  send: (path: "all", body: object) => Promise<string | null>,
): Promise<{ readonly sent: boolean; readonly problem: string | null }> {
  const no = { sent: false, problem: null };
  // `found` was read a moment ago: a league chosen by hand stays exactly as it is.
  if (found.all !== null || found.watching || found.otherLeagues) return no;
  const problem = await send("all", allBody(props, true, false));
  return { sent: problem === null, problem };
}

interface Setters {
  readonly setState: (state: State) => void;
  readonly setNote: (note: string | null) => void;
  readonly setUnclear: (unclear: boolean) => void;
}

/** Reading back what the server holds, and finishing a turn-on that stopped halfway. */
function syncing(
  props: PhoneAlertsProps,
  { setState, setNote, setUnclear }: Setters,
  send: (path: "all", body: object) => Promise<string | null>,
) {
  /**
   * The status couldn't be read. While turning on, the phone is saved, so the card stays and
   * says what is missing (`keep`); otherwise the card stays as it was. Never drops the card.
   */
  const settle = (held: Device | null, found: State, keep: boolean): void => {
    if (found.kind !== "check-failed" && found.kind !== "unsure") {
      setState(found);
      return;
    }
    if (keep && held !== null) setState(almost(held));
    setNote(keep ? ALMOST_UNREAD : UNSURE_SAVED);
    setUnclear(true);
  };
  /** After a change that got no answer: ask the server what it really holds. */
  const recheck = async (): Promise<void> => {
    settle(null, await find(props), false);
  };
  /** Turning on isn't done until a league is chosen. */
  const finish = async (held: Device): Promise<void> => {
    const found = await find(props);
    if (found.kind !== "on") {
      settle(held, found, true);
      return;
    }
    const chose = await chooseAll(props, found, send);
    if (chose.problem !== null) {
      setState(almost(held));
      setNote(chose.problem);
      return;
    }
    settle(held, chose.sent ? await find(props) : found, true);
  };
  return { recheck, finish };
}

/** The buttons that act on this phone. */
function phoneSteps(
  props: PhoneAlertsProps,
  { setState, setNote }: Pick<Setters, "setState" | "setNote">,
  act: (work: () => Promise<void>) => void,
  send: (path: Parameters<typeof sendAlerts>[3], body: object) => Promise<string | null>,
  finish: (held: Device) => Promise<void>,
) {
  const { browser } = props;
  const turnOn = (publicKey: string): void =>
    act(async () => {
      const device = await browser.subscribe(publicKey);
      if (device === null) {
        setNote(browser.blocked() ? blockedText() : FAILED);
        return;
      }
      const problem = await send("devices", device);
      if (problem !== null) {
        setNote(problem);
        return;
      }
      await finish(device);
    });
  const turnOff = (device: Device): void =>
    act(async () => {
      const problem = await send("devices/remove", { endpoint: device.endpoint });
      // No answer: this phone stops either way once the browser lets go of it.
      if (problem !== null && problem !== LOST) {
        setNote(problem);
        return;
      }
      await browser.unsubscribe();
      setState(await find(props));
    });
  const test = (device: Device): void =>
    act(async () => {
      setNote((await send("test", { endpoint: device.endpoint })) ?? TEST_SENT);
    });
  return { turnOn, turnOff, test };
}

/** Which box is waiting for the server's answer. */
type Saving = "all" | "allWaivers" | "league" | "leagueWaivers" | "recap" | "drafts";

/** What the card shows and what its buttons do. */
function usePhoneAlerts(props: PhoneAlertsProps) {
  const { serverUrl, fetch, token, browser, platform, leagueId, username } = props;
  const [state, setState] = useState<State>({ kind: "loading" });
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState<Saving | null>(null);
  /** A change got no answer and the status couldn't be read either: Try again reads it. */
  const [unclear, setUnclear] = useState(false);
  useEffect(() => {
    let live = true;
    setState({ kind: "loading" });
    setNote(null);
    setUnclear(false);
    void find({ serverUrl, fetch, token, browser, platform, leagueId, username }).then((found) => {
      if (live) setState(found);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, browser, platform, leagueId, username]);

  const act = (work: () => Promise<void>, box: Saving | null = null): void => {
    setBusy(true);
    setSaving(box);
    setNote(null);
    setUnclear(false);
    void work()
      .catch(() => setNote(FAILED))
      .finally(() => {
        setBusy(false);
        setSaving(null);
      });
  };
  const send = (path: Parameters<typeof sendAlerts>[3], body: object) =>
    sendAlerts(fetch, serverUrl, token, path, body);
  const { recheck, finish } = syncing(props, { setState, setNote, setUnclear }, send);
  const { turnOn, turnOff, test } = phoneSteps(props, { setState, setNote }, act, send, finish);
  const setAll = (on: boolean, waivers: boolean, box: Saving): void =>
    act(async () => {
      if (state.kind !== "on") return;
      const problem = await send("all", allBody(props, on, waivers));
      if (problem === null || problem === LOST) await recheck();
      else setNote(problem);
      // A clean save says so; a read that failed has already put its own words there.
      // (`act` cleared the note when this started, so only words from this save can be there.)
      if (problem === null) setNote((now) => now ?? SAVED);
    }, box);
  const setDrafts = (on: boolean): void =>
    act(async () => {
      if (state.kind !== "on") return;
      const problem = await send("drafts", {
        on,
        username: username ?? "",
        timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      });
      if (problem === null || problem === LOST) await recheck();
      else setNote(problem);
      if (problem === null) setNote((now) => now ?? SAVED);
    }, "drafts");
  const show = (watching: boolean, waivers: boolean, recap: boolean): void =>
    setState((now) => (now.kind === "on" ? { ...now, watching, waivers, recap } : now));
  const watch = (on: boolean, waivers: boolean, recap: boolean, box: Saving): void =>
    act(async () => {
      if (state.kind !== "on") return;
      // Shown at once (with "Saving…"), and put back if the server says no.
      show(on, on && waivers, on && recap);
      const problem = await send("leagues", leagueBody(props, on, waivers, recap));
      if (problem === null) {
        setNote(SAVED);
        return;
      }
      if (problem === LOST) return recheck();
      setNote(problem);
      show(state.watching, state.waivers, state.recap);
    }, box);
  const retry = (): void =>
    act(async () => {
      if (state.kind === "on" && state.almost) await finish(state.device);
      else if (state.kind === "on") await recheck();
      else setState(await find(props));
    });
  const actions = { turnOn, turnOff, test, watch, setAll, setDrafts, retry };
  return { state, note, busy, saving, unclear, ...actions };
}

type Controls = ReturnType<typeof usePhoneAlerts>;

function Saving(props: { readonly on: boolean }): JSX.Element | null {
  return props.on ? (
    <p class="otl-note" role="status">
      Saving…
    </p>
  ) : null;
}

function AllLeagues(props: {
  readonly alerts: Controls;
  readonly platform: Platform;
  readonly username: string | null;
  readonly all: boolean;
  readonly waivers: boolean;
  readonly leftOut: readonly string[];
}): JSX.Element {
  const { busy, setAll } = props.alerts;
  return (
    <>
      <label class="otl-watch">
        <input
          type="checkbox"
          checked={props.all}
          {...hold(busy)}
          onChange={(event) => !busy && setAll(event.currentTarget.checked, props.waivers, "all")}
        />
        <span>{ALL_LABEL}</span>
      </label>
      <Saving on={props.alerts.saving === "all"} />
      {props.all && (
        <label class="otl-watch">
          <input
            type="checkbox"
            checked={props.waivers}
            {...hold(busy)}
            onChange={(event) => !busy && setAll(true, event.currentTarget.checked, "allWaivers")}
          />
          <span>{ALL_WAIVERS_LABEL}</span>
        </label>
      )}
      {props.all && <Saving on={props.alerts.saving === "allWaivers"} />}
      {props.all && props.leftOut.length > 0 && (
        <p class="otl-note">{LEFT_OUT + props.leftOut.join(", ")}.</p>
      )}
      {props.all && props.platform === "espn" && props.username === null && (
        <p class="otl-note">{SLEEPER_NOTE}</p>
      )}
    </>
  );
}

function Drafts(props: {
  readonly alerts: Controls;
  readonly on: boolean;
  readonly all: boolean;
}): JSX.Element {
  const { busy, setDrafts } = props.alerts;
  return (
    <>
      <label class="otl-watch">
        <input
          type="checkbox"
          checked={props.on}
          {...hold(busy)}
          onChange={(event) => !busy && setDrafts(event.currentTarget.checked)}
        />
        <span>{DRAFTS_LABEL}</span>
      </label>
      <Saving on={props.alerts.saving === "drafts"} />
      {props.all && props.on && <p class="otl-note">{DRAFTS_TOO}</p>}
    </>
  );
}

function League(props: {
  readonly alerts: Controls;
  readonly platform: Platform;
  readonly watching: boolean;
  readonly waivers: boolean;
  readonly recap: boolean;
}): JSX.Element {
  const { busy, watch } = props.alerts;
  return (
    <>
      <label class="otl-watch">
        <input
          type="checkbox"
          checked={props.watching}
          {...hold(busy)}
          onChange={(event) =>
            !busy && watch(event.currentTarget.checked, props.waivers, props.recap, "league")
          }
        />
        <span>Alert me before kickoff for this league</span>
      </label>
      <Saving on={props.alerts.saving === "league"} />
      {props.watching && (
        <label class="otl-watch">
          <input
            type="checkbox"
            checked={props.waivers}
            {...hold(busy)}
            onChange={(event) =>
              !busy && watch(true, event.currentTarget.checked, props.recap, "leagueWaivers")
            }
          />
          <span>
            Also waiver moves: the evening before claims run, Sunday and Monday night, and before
            your trade deadline
          </span>
        </label>
      )}
      <Saving on={props.alerts.saving === "leagueWaivers"} />
      {props.watching && (
        <label class="otl-watch">
          <input
            type="checkbox"
            checked={props.recap}
            {...hold(busy)}
            onChange={(event) =>
              !busy && watch(true, props.waivers, event.currentTarget.checked, "recap")
            }
          />
          <span>
            {RECAP_LABEL}: {RECAP_NOTE}
          </span>
        </label>
      )}
      <Saving on={props.alerts.saving === "recap"} />
      {props.platform === "espn" && <p class="otl-note">{ESPN_NOTE}</p>}
    </>
  );
}

/** A test alert, and turning this phone off. */
function Actions(props: { readonly alerts: Controls; readonly device: Device }): JSX.Element {
  const { busy, test, turnOff } = props.alerts;
  return (
    <p class="otl-alert-actions">
      <button
        type="button"
        class="ot-btn"
        {...hold(busy)}
        onClick={() => !busy && test(props.device)}
      >
        Send a test alert
      </button>
      <button
        type="button"
        class="otl-refresh"
        {...hold(busy)}
        onClick={() => !busy && turnOff(props.device)}
      >
        Turn off
      </button>
    </p>
  );
}

function Switch(props: {
  readonly alerts: Controls;
  readonly platform: Platform;
  readonly username: string | null;
}): JSX.Element | null {
  const { state, busy, turnOn } = props.alerts;
  if (state.kind === "off") {
    return (
      <>
        <p class="otl-note">
          Get a notification shortly before kickoff, only when a starter is out or a swap worth a
          point or more is open.
        </p>
        <button
          type="button"
          class="ot-btn"
          {...hold(busy)}
          onClick={() => !busy && turnOn(state.publicKey)}
        >
          Turn on alerts
        </button>
      </>
    );
  }
  if (state.kind !== "on") return null;
  const noLeague = state.all !== true && !state.watching && !state.otherLeagues;
  return (
    <>
      <p>{state.almost ? ALMOST : noLeague ? NO_LEAGUE : "Alerts are on for this phone."}</p>
      {state.almost && (
        <button
          type="button"
          class="ot-btn"
          {...hold(busy)}
          onClick={() => !busy && props.alerts.retry()}
        >
          Finish
        </button>
      )}
      {!state.almost && (
        <>
          <AllLeagues
            alerts={props.alerts}
            platform={props.platform}
            username={props.username}
            all={state.all === true}
            waivers={state.allWaivers}
            leftOut={state.leftOut}
          />
          <League
            alerts={props.alerts}
            platform={props.platform}
            watching={state.watching}
            waivers={state.waivers}
            recap={state.recap}
          />
          {(state.watching || state.all === true) && <p class="otl-note">{SATURDAY_NOTE}</p>}
          <Drafts alerts={props.alerts} on={state.drafts} all={state.all === true} />
        </>
      )}
      <Actions alerts={props.alerts} device={state.device} />
    </>
  );
}

/** What the card says and offers, under its title. */
function CardBody(props: {
  readonly alerts: Controls;
  readonly of: PhoneAlertsProps;
}): JSX.Element {
  const { alerts, of } = props;
  const { state, note } = alerts;
  const unread = state.kind === "check-failed" || state.kind === "unsure";
  return (
    <>
      {unread && (
        <>
          <p class="otl-note">{state.kind === "unsure" ? UNSURE_PHONE : CHECK_FAILED}</p>
          {state.kind === "unsure" && state.reason !== null && (
            <p class="otl-note">{state.reason}</p>
          )}
          <button
            type="button"
            class="ot-btn"
            {...hold(alerts.busy)}
            onClick={() => !alerts.busy && alerts.retry()}
          >
            Try again
          </button>
        </>
      )}
      {state.kind === "unavailable" && <p class="otl-note">{state.reason}</p>}
      {state.kind === "install" && (
        <InstallSteps
          platform={of.platform}
          leagueId={of.leagueId}
          username={of.username}
          withKey={of.token !== ""}
        />
      )}
      {state.kind === "unsupported" && (
        <p class="otl-note">This browser can't receive alerts. Try Chrome or Safari on a phone.</p>
      )}
      <Switch alerts={alerts} platform={of.platform} username={of.username} />
      <div role="status">{note !== null && <p class="otl-note">{note}</p>}</div>
      {alerts.unclear && state.kind === "on" && !state.almost && (
        <button
          type="button"
          class="ot-btn"
          {...hold(alerts.busy)}
          onClick={() => !alerts.busy && alerts.retry()}
        >
          Try again
        </button>
      )}
    </>
  );
}

/** Whether the card opens as one closed line: in one column, when it was found on and set for
 * this league, so there is nothing left to do in it. Settled by what was found: a tap in the
 * card never folds it under the finger. */
function useFolded(state: State): boolean {
  const short = useShort();
  const found = useRef<boolean | null>(null);
  if (state.kind === "loading") found.current = null;
  else found.current ??= isSet(state);
  return short && found.current === true;
}

const isSet = (state: State): boolean =>
  state.kind === "on" && !state.almost && (state.watching || state.all === true);

export function PhoneAlerts(props: PhoneAlertsProps): JSX.Element | null {
  const alerts = usePhoneAlerts(props);
  const { state } = alerts;
  const folded = useFolded(state);
  if (state.kind === "loading" || state.kind === "hidden") return null;
  const title = (
    <h2 id="otl-alerts-title" tabIndex={-1}>
      Phone alerts
    </h2>
  );
  const body = <CardBody alerts={alerts} of={props} />;
  if (folded) {
    return (
      <details class="ots-card otl-alerts">
        <summary>
          {title} {isSet(state) && <span class="otl-alerts-on">On</span>}
        </summary>
        {body}
      </details>
    );
  }
  return (
    <section class="ots-card otl-alerts" aria-labelledby="otl-alerts-title">
      {title}
      {body}
    </section>
  );
}
