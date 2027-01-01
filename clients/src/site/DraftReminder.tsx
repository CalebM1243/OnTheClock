/**
 * "Remind me before my drafts" in the card shown before a draft (docs/ALERTS.md). One tap
 * turns this phone on too. Shows nothing when alerts can't be had here (signed out, not
 * set up, a browser without them).
 */
import type { JSX } from "preact";
import { useEffect, useId, useMemo, useState } from "preact/hooks";

import type { LeagueFetch } from "../league/load";
import {
  loadAlerts,
  phoneKept,
  pushBrowser,
  sendAlerts,
  type PushBrowser,
} from "../league/phone-alerts";
import { SLEEPER_USER_KEY } from "./league-link";
import type { TextStore } from "../dashboard/remembered";

export const DRAFT_LABEL = "Remind me before my drafts";
export const DRAFT_HINT = "A phone alert the evening before and an hour before.";
export const IPHONE_FIRST =
  "For draft reminders on an iPhone, add Handcuff to your Home Screen first.";
export const IPHONE_HOW = "Show me how";
export const PHONE_REFUSED = "Couldn't turn on alerts. Allow notifications, then try again.";
/** The League page keeps the Sleeper name under this. */
const LEAGUE_USER_KEY = "ontheclock.league.sleeperUser";

export interface DraftReminderProps {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: LeagueFetch;
  readonly storage: TextStore;
  /** This browser's phone alerts; tests pass their own. */
  readonly browser?: PushBrowser | undefined;
}

interface State {
  readonly publicKey: string;
  readonly on: boolean;
}

export function DraftReminder(props: DraftReminderProps): JSX.Element | null {
  const { serverUrl, token, fetch, storage } = props;
  const browser = useMemo(() => props.browser ?? pushBrowser(window), [props.browser]);
  const [state, setState] = useState<State | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const hint = useId();
  useEffect(() => {
    let live = true;
    if (!browser.supported && !browser.ios) return;
    void (async () => {
      const got = await loadAlerts(fetch, serverUrl, token);
      if (got.kind !== "ok" || !got.status.available || got.status.publicKey === null) return;
      const { publicKey, draftReminders } = got.status;
      // "On" means on for this phone, so it is only shown ticked when the server keeps it.
      const phone = await browser.current(publicKey).catch(() => null);
      const on =
        (draftReminders ?? false) &&
        phone !== null &&
        (await phoneKept(fetch, serverUrl, token, phone)) === true;
      if (live) setState({ publicKey, on });
    })();
    return () => {
      live = false;
    };
  }, [serverUrl, token, fetch, browser]);
  if (state === null) return null;
  if (browser.ios && !browser.installed) {
    // The Guide, not the Lineup tab: that one is closed until the league has drafted.
    return (
      <p class="ots-league-note">
        {IPHONE_FIRST} <a href="/app/guide/#add-to-phone">{IPHONE_HOW}</a>
      </p>
    );
  }

  const change = async (on: boolean): Promise<string | null> => {
    if (on) {
      // First: a browser only asks for permission while the tap is being handled.
      const device = await browser.subscribe(state.publicKey);
      if (device === null) return PHONE_REFUSED;
      const problem = await sendAlerts(fetch, serverUrl, token, "devices", device);
      if (problem !== null) return problem;
    }
    const username =
      storage.getItem(LEAGUE_USER_KEY)?.trim() || storage.getItem(SLEEPER_USER_KEY)?.trim() || "";
    return sendAlerts(fetch, serverUrl, token, "drafts", {
      on,
      username: /^[A-Za-z0-9_]{0,40}$/.test(username) ? username : "",
      timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    });
  };
  const press = (on: boolean): void => {
    setBusy(true);
    setNote(null);
    void change(on)
      .catch(() => PHONE_REFUSED)
      .then((problem) => {
        if (problem === null) setState({ ...state, on });
        setNote(problem);
        setBusy(false);
      });
  };
  return (
    <div class="ots-ready-remind">
      <label class="ots-ready-tap">
        <input
          type="checkbox"
          checked={state.on}
          aria-disabled={busy}
          aria-describedby={hint}
          onClick={(event) => busy && event.preventDefault()}
          onChange={(event) => !busy && press(event.currentTarget.checked)}
        />
        <span>{DRAFT_LABEL}</span>
      </label>
      <p class="ots-league-note ots-ready-hint" id={hint}>
        {DRAFT_HINT}
      </p>
      <div role="status">{note === null ? null : <p class="ots-league-note">{note}</p>}</div>
    </div>
  );
}
