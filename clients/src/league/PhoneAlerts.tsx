/**
 * The "Phone alerts" card on the Lineup tab (docs/ALERTS.md): the steps an iPhone needs
 * first, turning this phone on and off, a test alert, and the alerts before kickoff for
 * the league shown.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { LeagueFetch, Platform } from "./load";
import { loadAlerts, sendAlerts, type Device, type PushBrowser } from "./phone-alerts";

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
  /** Nothing to show: no key yet, or the server didn't answer (the tab says so). */
  | { readonly kind: "hidden" }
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
    };

export const BLOCKED =
  "Notifications are blocked for OnTheClock. Allow them in your phone's settings, then try again.";
const FAILED = "This browser couldn't turn alerts on. Try again in a moment.";
export const ESPN_NOTE =
  "ESPN alerts use your lineup from the last time the league was open on ESPN, and say when " +
  "that was. Open it after you change your lineup.";
export const SATURDAY_NOTE = "Also Saturday evening, if your Sunday lineup needs a change.";
export const TEST_SENT = "Sent. It should arrive in a few seconds.";

async function find(props: PhoneAlertsProps): Promise<State> {
  const { serverUrl, fetch, token, browser } = props;
  const answer = await loadAlerts(fetch, serverUrl, token);
  if (answer.kind !== "ok") return { kind: "hidden" };
  const { available, reason, publicKey, leagues } = answer.status;
  if (!available || publicKey === null) {
    return { kind: "unavailable", reason: reason ?? "Phone alerts are not set up." };
  }
  if (browser.ios && !browser.installed) return { kind: "install" };
  if (!browser.supported) return { kind: "unsupported" };
  const device = await browser.current(publicKey).catch(() => null);
  if (device === null) return { kind: "off", publicKey };
  // The server may have lost it (another account signed in here): say "on" only if kept.
  const problem = await sendAlerts(fetch, serverUrl, token, "devices", device);
  if (problem !== null) return { kind: "off", publicKey };
  const watched = (leagues ?? []).find(
    (l) => l.platform === props.platform && l.leagueId === props.leagueId,
  );
  return {
    kind: "on",
    device,
    watching: watched !== undefined,
    waivers: watched?.waivers === true,
  };
}

function InstallSteps(): JSX.Element {
  return (
    <>
      <p>An iPhone only sends alerts to apps on your Home Screen. Do this once:</p>
      <ol class="otl-steps">
        <li>
          In Safari, tap the <strong>Share</strong> button.
        </li>
        <li>
          Choose <strong>Add to Home Screen</strong>, then <strong>Add</strong>.
        </li>
        <li>Open OnTheClock from your Home Screen and sign in again there.</li>
        <li>Come back to the Lineup tab and turn alerts on.</li>
      </ol>
      <p class="otl-note">Needs iOS 16.4 or newer.</p>
    </>
  );
}

/** What the card shows and what its buttons do. */
function usePhoneAlerts(props: PhoneAlertsProps) {
  const { serverUrl, fetch, token, browser, platform, leagueId, username } = props;
  const [state, setState] = useState<State>({ kind: "loading" });
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    setState({ kind: "loading" });
    setNote(null);
    void find({ serverUrl, fetch, token, browser, platform, leagueId, username }).then((found) => {
      if (live) setState(found);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, browser, platform, leagueId, username]);

  const act = (work: () => Promise<void>): void => {
    setBusy(true);
    setNote(null);
    void work()
      .catch(() => setNote(FAILED))
      .finally(() => setBusy(false));
  };
  const send = (path: Parameters<typeof sendAlerts>[3], body: object) =>
    sendAlerts(fetch, serverUrl, token, path, body);
  const turnOn = (publicKey: string): void =>
    act(async () => {
      const device = await browser.subscribe(publicKey);
      if (device === null) {
        setNote(browser.blocked() ? BLOCKED : FAILED);
        return;
      }
      const problem = await send("devices", device);
      if (problem === null) setState(await find(props));
      else setNote(problem);
    });
  const turnOff = (device: Device): void =>
    act(async () => {
      const problem = await send("devices/remove", { endpoint: device.endpoint });
      if (problem !== null) {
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
  const show = (watching: boolean, waivers: boolean): void =>
    setState((now) => (now.kind === "on" ? { ...now, watching, waivers } : now));
  const watch = (on: boolean, waivers: boolean): void =>
    act(async () => {
      if (state.kind !== "on") return;
      // Shown at once, and put back if the server says no.
      show(on, on && waivers);
      const problem = await send("leagues", {
        platform,
        leagueId,
        username: username ?? "",
        timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        on,
        waivers: on && waivers,
      });
      if (problem !== null) {
        setNote(problem);
        show(state.watching, state.waivers);
      }
    });
  return { state, note, busy, turnOn, turnOff, test, watch };
}

type Controls = ReturnType<typeof usePhoneAlerts>;

function League(props: {
  readonly alerts: Controls;
  readonly platform: Platform;
  readonly watching: boolean;
  readonly waivers: boolean;
}): JSX.Element {
  const { busy, watch } = props.alerts;
  return (
    <>
      <label class="otl-watch">
        <input
          type="checkbox"
          checked={props.watching}
          disabled={busy}
          onChange={(event) => watch(event.currentTarget.checked, props.waivers)}
        />
        <span>Alert me before kickoff for this league</span>
      </label>
      {props.watching && <p class="otl-note">{SATURDAY_NOTE}</p>}
      {props.watching && (
        <label class="otl-watch">
          <input
            type="checkbox"
            checked={props.waivers}
            disabled={busy}
            onChange={(event) => watch(true, event.currentTarget.checked)}
          />
          <span>Also tell me about waiver moves on Sunday and Monday night</span>
        </label>
      )}
      {props.platform === "espn" && <p class="otl-note">{ESPN_NOTE}</p>}
    </>
  );
}

function Switch(props: {
  readonly alerts: Controls;
  readonly platform: Platform;
}): JSX.Element | null {
  const { state, busy, turnOn, turnOff, test } = props.alerts;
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
          disabled={busy}
          onClick={() => turnOn(state.publicKey)}
        >
          Turn on alerts
        </button>
      </>
    );
  }
  if (state.kind !== "on") return null;
  return (
    <>
      <p>Alerts are on for this phone.</p>
      <League
        alerts={props.alerts}
        platform={props.platform}
        watching={state.watching}
        waivers={state.waivers}
      />
      <p class="otl-alert-actions">
        <button type="button" class="ot-btn" disabled={busy} onClick={() => test(state.device)}>
          Send a test alert
        </button>
        <button
          type="button"
          class="otl-refresh"
          disabled={busy}
          onClick={() => turnOff(state.device)}
        >
          Turn off
        </button>
      </p>
    </>
  );
}

export function PhoneAlerts(props: PhoneAlertsProps): JSX.Element | null {
  const alerts = usePhoneAlerts(props);
  const { state, note } = alerts;
  if (state.kind === "loading" || state.kind === "hidden") return null;
  return (
    <section class="ots-card otl-alerts" aria-labelledby="otl-alerts-title">
      <h2 id="otl-alerts-title">Phone alerts</h2>
      {state.kind === "unavailable" && <p class="otl-note">{state.reason}</p>}
      {state.kind === "install" && <InstallSteps />}
      {state.kind === "unsupported" && (
        <p class="otl-note">This browser can't receive alerts. Try Chrome or Safari on a phone.</p>
      )}
      <Switch alerts={alerts} platform={props.platform} />
      {note !== null && (
        <p class="otl-note" role="status">
          {note}
        </p>
      )}
    </section>
  );
}
