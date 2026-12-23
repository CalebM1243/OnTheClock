/**
 * The "Phone alerts" card on the Lineup tab (docs/ALERTS.md): the steps an iPhone needs
 * first, turning this phone on and off, and a test alert.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { LeagueFetch } from "./load";
import { loadAlerts, sendAlerts, type Device, type PushBrowser } from "./phone-alerts";

export interface PhoneAlertsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly browser: PushBrowser;
}

type State =
  | { readonly kind: "loading" }
  /** Nothing to show: no key yet, or the server didn't answer (the tab says so). */
  | { readonly kind: "hidden" }
  | { readonly kind: "unavailable"; readonly reason: string }
  | { readonly kind: "install" }
  | { readonly kind: "unsupported" }
  | { readonly kind: "off"; readonly publicKey: string }
  | { readonly kind: "on"; readonly device: Device };

export const BLOCKED =
  "Notifications are blocked for OnTheClock. Allow them in your phone's settings, then try again.";
const FAILED = "This browser couldn't turn alerts on. Try again in a moment.";
export const TEST_SENT = "Sent. It should arrive in a few seconds.";

async function find(props: PhoneAlertsProps): Promise<State> {
  const { serverUrl, fetch, token, browser } = props;
  const answer = await loadAlerts(fetch, serverUrl, token);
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
  return problem === null ? { kind: "on", device } : { kind: "off", publicKey };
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
  const { serverUrl, fetch, token, browser } = props;
  const [state, setState] = useState<State>({ kind: "loading" });
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    setState({ kind: "loading" });
    setNote(null);
    void find({ serverUrl, fetch, token, browser }).then((found) => {
      if (live) setState(found);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, browser]);

  const act = (work: () => Promise<void>): void => {
    setBusy(true);
    setNote(null);
    void work()
      .catch(() => setNote(FAILED))
      .finally(() => setBusy(false));
  };
  const send = (path: "devices" | "devices/remove" | "test", body: object) =>
    sendAlerts(fetch, serverUrl, token, path, body);
  const turnOn = (publicKey: string): void =>
    act(async () => {
      const device = await browser.subscribe(publicKey);
      if (device === null) {
        setNote(browser.blocked() ? BLOCKED : FAILED);
        return;
      }
      const problem = await send("devices", device);
      if (problem === null) setState({ kind: "on", device });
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
  return { state, note, busy, turnOn, turnOff, test };
}

type Controls = ReturnType<typeof usePhoneAlerts>;

function Switch(props: { readonly alerts: Controls }): JSX.Element | null {
  const { state, busy, turnOn, turnOff, test } = props.alerts;
  if (state.kind === "off") {
    return (
      <>
        <p class="otl-note">
          Turn alerts on for this phone, then send yourself a test. Alerts before kickoff are not
          sent yet.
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
      <p>Alerts are on for this phone. Alerts before kickoff are not sent yet.</p>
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
      <Switch alerts={alerts} />
      {note !== null && (
        <p class="otl-note" role="status">
          {note}
        </p>
      )}
    </section>
  );
}
