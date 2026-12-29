/**
 * The "Phone alerts" card on the Lineup tab (docs/ALERTS.md): the steps an iPhone needs
 * first, turning this phone on and off, a test alert, and the alerts before kickoff for
 * the league shown. Everything else is chosen on the account page (`#alerts`).
 */
import type { JSX } from "preact";
import { useEffect, useId, useLayoutEffect, useRef, useState } from "preact/hooks";

import { useHeadingOnNew } from "../site/AgainButton";
import { IphoneSteps } from "../site/IphoneSteps";
import { keepCarry } from "./iphone-carry";
import type { LeagueFetch, Platform } from "./load";
import {
  allBody,
  ARRIVED,
  blockedText,
  droppedWords,
  FAILED,
  loadAlerts,
  LOST,
  NOT_ARRIVED,
  phoneKept,
  SAVED,
  sendAlerts,
  TEST_SENT,
  watchTest,
  type Device,
  type PushBrowser,
  type Status,
  type TestWatch,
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

export const LEAGUE_LABEL = "Alert me before kickoff for this league";
export const SETTINGS_HREF = "/app/account/#alerts";
export const SETTINGS_LINK = "Choose which alerts you get";

export const YAHOO_NOTE =
  "A Yahoo lineup is read Saturday evening and about 45 minutes before kickoff.";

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

type State = {
  /** When a push service dropped one of the account's phones (epoch seconds). */
  readonly droppedAt?: number;
} & (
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
  | { readonly kind: "off"; readonly publicKey: string; readonly renew?: boolean }
  | {
      readonly kind: "on";
      readonly device: Device;
      readonly watching: boolean;
      /** The league shown has waiver or recap alerts, which stay when kickoff ones go. */
      readonly more: boolean;
      /** "Alert me for all my leagues": on, off, or `null` when never chosen. */
      readonly all: boolean | null;
      /** Some league other than the one shown is kept (on any platform). */
      readonly otherLeagues: boolean;
      /** Some league other than the one shown gets an alert. */
      readonly othersOn: boolean;
      /** Saved on the server, but the step that chooses a league isn't done (or unread). */
      readonly almost: boolean;
    }
);

export const ESPN_NOTE =
  "ESPN alerts use your lineup as it was last read, and say when that was. Unless the " +
  "extension keeps the league up to date, that is your last visit: open it on ESPN after " +
  "you change your lineup.";
export const SATURDAY_NOTE = "Also Saturday evening, if your Sunday lineup needs a change.";
export const CHECK_FAILED = "Couldn't check your alerts.";
export const UNSURE_PHONE = "Couldn't check whether alerts are on for this phone.";
export const UNSURE_SAVED = "Couldn't tell whether that was saved.";
export const ALMOST_UNREAD = "Couldn't check which leagues are chosen.";
export const ALMOST = "Almost done: this phone is on, but no league is chosen yet.";
export const NO_LEAGUE = "This phone can get alerts, but no league is chosen, so none will come.";

async function find(props: PhoneAlertsProps): Promise<State> {
  const { serverUrl, fetch, token } = props;
  const answer = await loadAlerts(fetch, serverUrl, token);
  if (answer.kind === "problem") return { kind: "check-failed" };
  if (answer.kind !== "ok") return { kind: "hidden" };
  const { droppedAt } = answer.status;
  const found = await thisPhone(props, answer.status);
  return droppedAt === undefined ? found : { ...found, droppedAt };
}

/** Where this phone stands, by the server's status and the browser. */
async function thisPhone(
  props: PhoneAlertsProps,
  status: Extract<Status, { kind: "ok" }>["status"],
): Promise<State> {
  const { serverUrl, fetch, token, browser } = props;
  const { available, reason, publicKey } = status;
  if (!available || publicKey === null) {
    return { kind: "unavailable", reason: reason ?? "Phone alerts are not set up." };
  }
  if (browser.ios && !browser.installed) return { kind: "install" };
  if (!browser.supported) return { kind: "unsupported" };
  const device = await browser.current(publicKey).catch(() => null);
  if (device === null) return { kind: "off", publicKey };
  // Turned off elsewhere, or another account's by now: say "on" only if the server keeps it.
  const kept = await phoneKept(fetch, serverUrl, token, device);
  if (typeof kept !== "boolean") return { kind: "unsure", reason: kept.why };
  if (!kept) return { kind: "off", publicKey, renew: true };
  return onState(props, device, status);
}

function onState(
  props: PhoneAlertsProps,
  device: Device,
  status: Extract<Status, { kind: "ok" }>["status"],
): State {
  const { leagues, allLeagues } = status;
  const watched = (leagues ?? []).find(
    (l) => l.platform === props.platform && l.leagueId === props.leagueId,
  );
  const others = (leagues ?? []).filter((l) => l !== watched);
  return {
    kind: "on",
    device,
    watching: watched !== undefined && !watched.muted && watched.kickoff,
    more: watched !== undefined && !watched.muted && (watched.waivers || watched.recap),
    all: allLeagues ?? null,
    otherLeagues: others.length > 0,
    othersOn: others.some((l) => !l.muted && (l.kickoff || l.waivers || l.recap)),
    almost: false,
  };
}

/** The phone is saved on the server but what else is saved couldn't be read. */
function almost(device: Device): State {
  return {
    kind: "on",
    device,
    watching: false,
    more: false,
    all: null,
    otherLeagues: false,
    othersOn: false,
    almost: true,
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

/**
 * What `/alerts/leagues` is sent for the league shown. Waivers and the recap aren't named,
 * so the server keeps them; a league that has one of them stays when kickoff alerts go.
 */
function leagueBody(props: PhoneAlertsProps, kickoff: boolean, more: boolean): object {
  return {
    platform: props.platform,
    leagueId: props.leagueId,
    username: props.username ?? "",
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    on: kickoff || more,
    kickoff,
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
  const problem = await send("all", allBody(props.username, true, false));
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
  watching: { current: TestWatch | null },
) {
  const { browser } = props;
  const turnOn = (publicKey: string, renew?: boolean): void =>
    act(async () => {
      const device = await browser.subscribe(publicKey, renew);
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
      // Listening first: the alert can get here before the server's answer does.
      const watch = watchTest(browser);
      watching.current = watch;
      const problem = await send("test", { endpoint: device.endpoint });
      setNote(problem ?? TEST_SENT);
      if (problem !== null) {
        watch.stop();
        // The server may have dropped this phone: then offer to turn it on again.
        const found = await find(props);
        if (found.kind === "off") setState(found);
        return;
      }
      // Not waited for by `act`: the buttons stay usable meanwhile.
      void watch.arrived().then((got) => setNote(got ? ARRIVED : NOT_ARRIVED));
    });
  return { turnOn, turnOff, test };
}

/** What the card shows and what its buttons do. */
function usePhoneAlerts(props: PhoneAlertsProps) {
  const { serverUrl, fetch, token, browser, platform, leagueId, username } = props;
  const [state, setState] = useState<State>({ kind: "loading" });
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  /** A change got no answer and the status couldn't be read either: Try again reads it. */
  const [unclear, setUnclear] = useState(false);
  const watching = useRef<TestWatch | null>(null);
  // Leaving the card, or showing another league, ends the wait for a test alert.
  useLayoutEffect(() => () => watching.current?.stop(), [leagueId, platform]);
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

  const act = (work: () => Promise<void>, box = false): void => {
    watching.current?.stop();
    setBusy(true);
    setSaving(box);
    setNote(null);
    setUnclear(false);
    void work()
      .catch(() => setNote(FAILED))
      .finally(() => {
        setBusy(false);
        setSaving(false);
      });
  };
  const send = (path: Parameters<typeof sendAlerts>[3], body: object) =>
    sendAlerts(fetch, serverUrl, token, path, body);
  const { recheck, finish } = syncing(props, { setState, setNote, setUnclear }, send);
  const { turnOn, turnOff, test } = phoneSteps(
    props,
    { setState, setNote },
    act,
    send,
    finish,
    watching,
  );
  const show = (watching: boolean): void =>
    setState((now) => (now.kind === "on" ? { ...now, watching } : now));
  const watch = (on: boolean): void =>
    act(async () => {
      if (state.kind !== "on") return;
      // Shown at once (with "Saving…"), and put back if the server says no.
      show(on);
      const problem = await send("leagues", leagueBody(props, on, state.more));
      if (problem === null) {
        setNote(SAVED);
        return;
      }
      if (problem === LOST) return recheck();
      setNote(problem);
      show(state.watching);
    }, true);
  const retry = (): void =>
    act(async () => {
      if (state.kind === "on" && state.almost) await finish(state.device);
      else if (state.kind === "on") await recheck();
      else setState(await find(props));
    });
  const actions = { turnOn, turnOff, test, watch, retry };
  return { state, note, busy, saving, unclear, ...actions };
}

type Controls = ReturnType<typeof usePhoneAlerts>;

function League(props: {
  readonly alerts: Controls;
  readonly platform: Platform;
  readonly watching: boolean;
  /** Some league is watched, so the Saturday message can come. */
  readonly saturday: boolean;
}): JSX.Element {
  const { busy, watch, saving } = props.alerts;
  const note = useId();
  return (
    <div class="otl-switch">
      <label class="otl-watch">
        <input
          type="checkbox"
          checked={props.watching}
          aria-describedby={props.saturday ? note : undefined}
          {...hold(busy)}
          onChange={(event) => !busy && watch(event.currentTarget.checked)}
        />
        <span>{LEAGUE_LABEL}</span>
      </label>
      {props.saturday && (
        <p class="otl-note otl-under" id={note}>
          {SATURDAY_NOTE}
        </p>
      )}
      {saving && (
        <p class="otl-note" role="status">
          Saving…
        </p>
      )}
      {props.platform === "espn" && <p class="otl-note">{ESPN_NOTE}</p>}
      {props.platform === "yahoo" && <p class="otl-note">{YAHOO_NOTE}</p>}
    </div>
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
          onClick={() => !busy && turnOn(state.publicKey, state.renew)}
        >
          Turn on alerts
        </button>
      </>
    );
  }
  if (state.kind !== "on") return null;
  const noLeague = state.all !== true && !state.watching && !state.more && !state.othersOn;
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
          Alert me for my leagues
        </button>
      )}
      {!state.almost && (
        <>
          <League
            alerts={props.alerts}
            platform={props.platform}
            watching={state.watching}
            saturday={props.platform !== "yahoo" && (state.watching || state.all === true)}
          />
          <p class="otl-note">
            <a href={SETTINGS_HREF}>{SETTINGS_LINK}</a>
          </p>
        </>
      )}
      <Actions alerts={props.alerts} device={state.device} />
    </>
  );
}

/** What the card says and offers, under its title. */
function CardBody(props: {
  readonly alerts: Controls;
  readonly platform: Platform;
  readonly of: PhoneAlertsProps;
}): JSX.Element {
  const { alerts, platform, of } = props;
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
      {state.droppedAt !== undefined && <p role="status">{droppedWords(state.droppedAt)}</p>}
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
      <Switch alerts={alerts} platform={platform} />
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

// A dropped phone keeps the card open: a closed one would hide the only word of it.
const isSet = (state: State): boolean =>
  state.kind === "on" &&
  state.droppedAt === undefined &&
  !state.almost &&
  (state.watching || state.all === true || state.more || state.othersOn);

export function PhoneAlerts(props: PhoneAlertsProps): JSX.Element | null {
  const alerts = usePhoneAlerts(props);
  const { state } = alerts;
  const folded = useFolded(state);
  const heading = useRef<HTMLHeadingElement>(null);
  // "Turn on", "Turn off", "Finish" and "Try again" go away once they have worked.
  const almost = state.kind === "on" && state.almost;
  useHeadingOnNew(state.kind === "loading" ? undefined : `${state.kind} ${almost}`, heading);
  if (state.kind === "loading" || state.kind === "hidden") return null;
  const title = (
    <h2 id="otl-alerts-title" tabIndex={-1} ref={heading}>
      Phone alerts
    </h2>
  );
  const body = <CardBody alerts={alerts} platform={props.platform} of={props} />;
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
