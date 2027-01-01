/**
 * "Phone alerts" on the account page (`/app/account/#alerts`, docs/ALERTS.md): this phone,
 * one switch for each kind of alert, and which leagues to leave out. Reachable all year,
 * whatever state the leagues are in; the Lineup tab keeps a short card.
 *
 * Every change is followed by a read, so the card shows what the server really holds.
 */
import { Fragment, type JSX } from "preact";
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";

import type { AlertsOut, WatchedOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { siteName } from "../league/platform-link";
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
  pushBrowser,
  SAVED,
  sendAlerts,
  TEST_SENT,
  watchTest,
  type Device,
  type PushBrowser,
  type TestWatch,
} from "../league/phone-alerts";
import { useHeadingOnNew } from "../site/AgainButton";
import { badgeOn, canBadge, switchBadge } from "../site/app-badge";
import { SLEEPER_USER_KEY } from "../site/league-link";
import { Messages } from "./Messages";

export const KICKOFF_LABEL = "Before kickoff and Saturday evening";
export const WAIVERS_LABEL = "Waivers and trade deadline";
export const RECAP_LABEL = "Your final score, and Tuesday's recap";
export const STATUS_LABEL = "When my player's status changes";
export const SCORES_LABEL = "Touchdowns";
export const THEIRS_LABEL = "Also my opponent's";
export const TENS_LABEL = "Every 10 points a starter of mine passes";
export const DRAFTS_LABEL = "Before my drafts";
export const NEAR_LABEL = "When my pick is near";
export const NEWS_LABEL = "Off-season news in my leagues";
export const ALL_LABEL = "All my leagues";
export const ALL_NOTE =
  "A league you join later is added by itself. Turning this on also turns on draft " +
  "reminders. Turning it off takes out the leagues it added.";
export const LEAGUES_HEAD = "Leagues";
export const NO_LEAGUE =
  "No league is chosen yet. Turn on all my leagues, or tick one on its Lineup tab.";
export const LEFT_OUT = "Ten leagues is the most. Left out: ";
export const YAHOO_BY_HAND = "A new Yahoo league is turned on from its Lineup tab.";
export const YAHOO_WAIVERS = "Before your trade deadline";
export const YAHOO_ALSO = "Yahoo leagues get the trade deadline only.";
export const SLEEPER_NOTE = "To include your Sleeper leagues, open one on the League page first.";
export const BADGE_LABEL = "Number on the app's icon";
export const BADGE_NOTE = "How many jobs are waiting for you. For this device only.";
export const THIS_OFF = "Turn off this device";
export const ALL_OFF = "Turn off on all devices";
export const ONE_OFF = "Turn off alerts";
export const UNREAD = "Couldn't check your alerts.";
export const UNSURE_PHONE = "Couldn't check whether alerts are on for this device.";
export const UNSURE_SAVED = "Couldn't tell whether that was saved.";

const NOTES = {
  kickoff: "A starter who is out, or a swap worth a point or more",
  waivers:
    "Before claims run and before your trade deadline. Also says when a player you follow is free",
  recap: "The score once your matchup is decided, and the recap when it's ready",
  status: "Ruled out, on injured reserve or back, Tuesday to Saturday. Not for Yahoo leagues yet",
  scores:
    "A message when your starter scores, while games are on. ESPN leagues go by the starters of your last visit to ESPN. Not for Yahoo leagues yet",
  drafts: "The evening before and an hour before",
  near: "Two picks before yours, unless the draft is on your screen. For Sleeper drafts, and ESPN drafts open on a computer. In a slow Sleeper draft, when your turn comes, but not between 10 PM and 8 AM",
  news: "Tuesdays from February to your draft, when the week's news touches your team or two leaguemates'. For the Sleeper and ESPN leagues ticked below",
} as const;
const LABELS = {
  kickoff: KICKOFF_LABEL,
  waivers: WAIVERS_LABEL,
  recap: RECAP_LABEL,
  status: STATUS_LABEL,
  scores: SCORES_LABEL,
} as const;
/** Kinds Yahoo's leagues don't have. */
const NOT_YAHOO: readonly Kind[] = ["status", "scores"];
type Kind = keyof typeof LABELS;
/** The League page keeps the Sleeper name under this. */
const LEAGUE_USER_KEY = "ontheclock.league.sleeperUser";

export interface AlertSettingsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly storage: TextStore;
  readonly browser: PushBrowser;
  /** The account page's key. */
  readonly token: string;
  /** Something was saved (the page's own count of phones may be old). */
  readonly onChange?: () => void;
}

interface View {
  readonly status: AlertsOut;
  /** This phone's subscription, when the server keeps it. */
  readonly device: Device | null;
  /** This phone holds a subscription the server says it doesn't keep. */
  readonly renew?: boolean;
  /** This phone has a subscription but the server wouldn't say whether it keeps it. */
  readonly unsure: boolean;
}

function sleeperName(storage: TextStore): string {
  const name =
    storage.getItem(LEAGUE_USER_KEY)?.trim() || storage.getItem(SLEEPER_USER_KEY)?.trim() || "";
  return /^[A-Za-z0-9_]{0,40}$/.test(name) ? name : "";
}

async function read(props: AlertSettingsProps): Promise<View | null> {
  const { serverUrl, fetch, token, browser } = props;
  const got = await loadAlerts(fetch, serverUrl, token);
  if (got.kind !== "ok") return null;
  const { publicKey } = got.status;
  const none = { status: got.status, device: null, unsure: false };
  if (publicKey === null || !browser.supported || (browser.ios && !browser.installed)) return none;
  const device = await browser.current(publicKey).catch(() => null);
  if (device === null) return none;
  // Turned off elsewhere, or another account's by now: say "on" only if the server keeps it.
  const kept = await phoneKept(fetch, serverUrl, token, device);
  if (typeof kept !== "boolean") return { ...none, unsure: true };
  return kept ? { ...none, device } : { ...none, renew: true };
}

/** What the card shows and what its controls do. */
function useSettings(props: AlertSettingsProps) {
  const { serverUrl, fetch, token, browser } = props;
  const [view, setView] = useState<View | null | "loading">("loading");
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  /** A box shows what was pressed until the server has answered. */
  const [pressed, setPressed] = useState<{ key: string; on: boolean } | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    void read(props).then((found) => {
      if (live) setView(found);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, browser, attempt]);

  const send = (path: Parameters<typeof sendAlerts>[3], body: object) =>
    sendAlerts(fetch, serverUrl, token, path, body);
  const watching = useRef<TestWatch | null>(null);
  // Leaving the card ends the wait for a test alert.
  useLayoutEffect(() => () => watching.current?.stop(), []);

  /** One change: `work` says why it failed (or `null`), then the server is read again. */
  const change = (
    work: () => Promise<string | null>,
    {
      done = SAVED,
      box,
      after,
    }: { done?: string; box?: { key: string; on: boolean }; after?: () => void } = {},
  ): void => {
    watching.current?.stop();
    setBusy(true);
    setNote(null);
    setPressed(box ?? null);
    void (async () => {
      const problem = await work().catch(() => FAILED);
      const found = await read(props);
      if (found !== null) setView(found);
      if (problem === LOST) setNote(found === null ? UNSURE_SAVED : null);
      else setNote(problem ?? done);
      if (problem === null) {
        props.onChange?.();
        after?.();
      }
    })().finally(() => {
      setBusy(false);
      setPressed(null);
    });
  };
  const test = (device: Device): void => {
    let watch: TestWatch | null = null;
    change(
      () => {
        // Listening first: the alert can get here before the server's answer does.
        watch = watching.current = watchTest(browser);
        return send("test", { endpoint: device.endpoint }).then((problem) => {
          if (problem !== null) watch?.stop();
          return problem;
        });
      },
      {
        done: TEST_SENT,
        // After "Sent", so that it has the last word.
        after: () => void watch?.arrived().then((got) => setNote(got ? ARRIVED : NOT_ARRIVED)),
      },
    );
  };
  const retry = (): void => {
    setView("loading");
    setNote(null);
    setAttempt((n) => n + 1);
  };
  return { view, note, busy, pressed, send, change, test, retry };
}

type Settings = ReturnType<typeof useSettings>;

/** A switch and the line that explains it. A press while saving is ignored; the box keeps
 * the keyboard focus, which a `disabled` one would lose. */
function Box(props: {
  readonly id: string;
  readonly settings: Settings;
  readonly label: string;
  readonly note?: string;
  readonly checked: boolean;
  readonly onChange: (on: boolean) => void;
}): JSX.Element {
  const under = useId();
  const { busy, pressed } = props.settings;
  return (
    <div class="ota-switch">
      <label>
        <input
          type="checkbox"
          checked={pressed?.key === props.id ? pressed.on : props.checked}
          aria-describedby={props.note === undefined ? undefined : under}
          aria-disabled={busy || undefined}
          onClick={(event) => busy && event.preventDefault()}
          onChange={(event) => !busy && props.onChange(event.currentTarget.checked)}
        />
        <span>{props.label}</span>
      </label>
      {props.note !== undefined && (
        <p class="ots-meaning" id={under}>
          {props.note}
        </p>
      )}
    </div>
  );
}

function Button(props: {
  readonly busy: boolean;
  readonly onPress: () => void;
  readonly children: string;
}): JSX.Element {
  return (
    <button
      type="button"
      class="ot-btn"
      data-wrap="true"
      aria-disabled={props.busy || undefined}
      onClick={() => !props.busy && props.onPress()}
    >
      {props.children}
    </button>
  );
}

/** What the buttons about this phone, and the other ones, do. */
function phoneActions(page: AlertSettingsProps, settings: Settings, view: View) {
  const { change, send } = settings;
  const { browser } = page;
  const { device, status } = view;
  const turnOn = (publicKey: string): void =>
    change(
      async () => {
        // First: a browser only asks for permission while the tap is being handled.
        const made = await browser.subscribe(publicKey, view.renew);
        if (made === null) return browser.blocked() ? blockedText() : FAILED;
        const problem = await send("devices", made);
        if (problem !== null) return problem;
        // Someone who has chosen nothing yet gets alerts in every league.
        if ((status.allLeagues ?? null) !== null || (status.leagues ?? []).length > 0) return null;
        return send("all", allBody(sleeperName(page.storage), true, false));
      },
      { done: "Alerts are on for this device." },
    );
  const turnOff = (held: Device): void =>
    change(async () => {
      const problem = await send("devices/remove", { endpoint: held.endpoint });
      // No answer: this phone stops either way once the browser lets go of it.
      if (problem !== null && problem !== LOST) return problem;
      await browser.unsubscribe();
      return problem;
    });
  const everywhere = (): void =>
    change(async () => {
      const problem = await send("off", {});
      if (problem === null && device !== null) await browser.unsubscribe();
      return problem;
    });
  return { turnOn, turnOff, everywhere };
}

type Actions = ReturnType<typeof phoneActions>;

/** Whether this phone gets alerts, or what stands in the way. */
function PhoneState(props: {
  readonly page: AlertSettingsProps;
  readonly settings: Settings;
  readonly view: View;
  readonly turnOn: Actions["turnOn"];
}): JSX.Element {
  const { page, view, turnOn } = props;
  const { busy, retry } = props.settings;
  const { browser } = page;
  const { device, status } = view;
  return view.unsure ? (
    <>
      <p>{UNSURE_PHONE}</p>
      <Button busy={busy} onPress={retry}>
        Try again
      </Button>
    </>
  ) : browser.ios && !browser.installed ? (
    <details class="otl-more">
      <summary>An iPhone only sends alerts to apps on your Home Screen. Do this once</summary>
      <ol class="otl-steps">
        <li>
          In Safari, tap the <strong>Share</strong> button.
        </li>
        <li>
          Choose <strong>Add to Home Screen</strong>, then <strong>Add</strong>.
        </li>
        <li>Open Handcuff from your Home Screen and sign in again there.</li>
        <li>Open Account there and turn alerts on.</li>
      </ol>
      <p class="otl-note">Needs iOS 16.4 or newer.</p>
    </details>
  ) : !browser.supported ? (
    <p>This browser can't receive alerts. Try Chrome or Safari on a phone.</p>
  ) : device === null ? (
    <>
      <p>Alerts are off on this device.</p>
      <Button busy={busy} onPress={() => status.publicKey !== null && turnOn(status.publicKey)}>
        Turn on alerts
      </Button>
    </>
  ) : (
    <p>Alerts are on for this device.</p>
  );
}

/** The switch for the number on the app's icon, only where there can be one: on an iPhone
 * that is the Home Screen app with alerts allowed. */
function IconNumber(props: {
  readonly page: AlertSettingsProps;
  readonly settings: Settings;
  readonly view: View;
}): JSX.Element | null {
  const { storage, browser } = props.page;
  const [on, setOn] = useState(() => badgeOn(storage));
  if (!canBadge() || (browser.ios && (!browser.installed || props.view.device === null))) {
    return null;
  }
  return (
    <Box
      id="badge"
      settings={props.settings}
      label={BADGE_LABEL}
      note={BADGE_NOTE}
      checked={on}
      onChange={(next) => {
        setOn(next);
        void switchBadge(storage, next, Date.now());
      }}
    />
  );
}

/** This phone: on, off and a test, and everything off in one tap. */
function ThisPhone(props: {
  readonly page: AlertSettingsProps;
  readonly settings: Settings;
  readonly view: View;
}): JSX.Element {
  const { page, settings, view } = props;
  const { busy, test } = settings;
  const { device, status } = view;
  const elsewhere = status.devices - (device === null ? 0 : 1);
  const { turnOn, turnOff, everywhere } = phoneActions(page, settings, view);
  return (
    <>
      {status.droppedAt !== undefined && <p role="status">{droppedWords(status.droppedAt)}</p>}
      <PhoneState page={page} settings={settings} view={view} turnOn={turnOn} />
      <p class="ota-alert-actions">
        {device !== null && (
          <>
            <Button busy={busy} onPress={() => test(device)}>
              Send a test alert
            </Button>
            <Button busy={busy} onPress={() => turnOff(device)}>
              {elsewhere > 0 ? THIS_OFF : ONE_OFF}
            </Button>
          </>
        )}
        {elsewhere > 0 && (
          <Button busy={busy} onPress={everywhere}>
            {ALL_OFF}
          </Button>
        )}
      </p>
    </>
  );
}

/** What the waiver switch says: Yahoo leagues have no waiver messages yet. */
function waiverNote(included: readonly WatchedOut[]): string {
  const yahoo = included.filter((l) => l.platform === "yahoo").length;
  if (yahoo === 0) return NOTES.waivers;
  return yahoo === included.length ? YAHOO_WAIVERS : `${NOTES.waivers}. ${YAHOO_ALSO}`;
}

/** What the touchdown alerts also say, for the whole account. */
function ScoreChoices(props: {
  readonly settings: Settings;
  readonly status: AlertsOut;
}): JSX.Element {
  const { settings, status } = props;
  const { change, send } = settings;
  const theirs = status.scoreTheirs ?? false;
  const tens = status.scoreTens ?? false;
  const choose = (key: string, on: boolean, body: object): void =>
    change(() => send("scores", body), { box: { key, on } });
  return (
    <div class="ota-score-choices">
      <Box
        id="theirs"
        settings={settings}
        label={THEIRS_LABEL}
        checked={theirs}
        onChange={(next) => choose("theirs", next, { theirs: next, tens })}
      />
      <Box
        id="tens"
        settings={settings}
        label={TENS_LABEL}
        checked={tens}
        onChange={(next) => choose("tens", next, { theirs, tens: next })}
      />
    </div>
  );
}

/** One switch for each kind, for every league that isn't left out. */
function Kinds(props: {
  readonly storage: TextStore;
  readonly settings: Settings;
  readonly status: AlertsOut;
}): JSX.Element {
  const { status, settings } = props;
  const { change, send } = settings;
  const included = (status.leagues ?? []).filter((l) => !l.muted);
  const chosen: Record<Kind, boolean> = {
    kickoff: status.allKickoff ?? true,
    waivers: status.allWaivers ?? false,
    recap: status.allRecap ?? false,
    status: status.allStatus ?? false,
    scores: status.allScores ?? false,
  };
  const has = (league: WatchedOut, kind: Kind): boolean =>
    (kind === "kickoff" ? league.kickoff : league[kind]) === true;
  return (
    <>
      {(Object.keys(LABELS) as Kind[]).map((kind) => {
        // Yahoo's leagues aren't counted for a kind they don't have.
        const counted = NOT_YAHOO.includes(kind)
          ? included.filter((l) => l.platform !== "yahoo")
          : included;
        const on = counted.filter((l) => has(l, kind)).length;
        const some = on > 0 && on < counted.length;
        const checked = counted.length > 0 ? on > 0 : chosen[kind];
        const box = (
          <Box
            key={kind}
            id={kind}
            settings={settings}
            label={LABELS[kind]}
            note={
              some
                ? `On for ${on} of ${counted.length} leagues.`
                : kind === "waivers"
                  ? waiverNote(included)
                  : NOTES[kind]
            }
            checked={checked}
            onChange={(next) =>
              change(() => send("kinds", { kind, on: next }), { box: { key: kind, on: next } })
            }
          />
        );
        if (kind !== "scores" || !checked) return box;
        return (
          <Fragment key={kind}>
            {box}
            <ScoreChoices settings={settings} status={status} />
          </Fragment>
        );
      })}
      <DraftSwitches storage={props.storage} settings={settings} status={status} />
    </>
  );
}

/** The switches about a draft (the reminders before it, the word that the person's pick is
 * near) and about the months before it (the news in their leagues). */
function DraftSwitches(props: {
  readonly storage: TextStore;
  readonly settings: Settings;
  readonly status: AlertsOut;
}): JSX.Element {
  const { status, settings } = props;
  const { change, send } = settings;
  return (
    <>
      <Box
        id="drafts"
        settings={settings}
        label={DRAFTS_LABEL}
        note={NOTES.drafts}
        checked={status.draftReminders ?? false}
        onChange={(next) =>
          change(
            () =>
              send("drafts", {
                on: next,
                username: "",
                timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
              }),
            { box: { key: "drafts", on: next } },
          )
        }
      />
      <Box
        id="near"
        settings={settings}
        label={NEAR_LABEL}
        note={NOTES.near}
        checked={status.nearPick ?? false}
        onChange={(next) =>
          change(
            () =>
              send("near", {
                on: next,
                username: sleeperName(props.storage),
                timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
              }),
            { box: { key: "near", on: next } },
          )
        }
      />
      <Box
        id="news"
        settings={settings}
        label={NEWS_LABEL}
        note={NOTES.news}
        checked={status.leagueNews ?? false}
        onChange={(next) =>
          change(
            () =>
              send("league-news", {
                on: next,
                username: sleeperName(props.storage),
                timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
              }),
            { box: { key: "news", on: next } },
          )
        }
      />
    </>
  );
}

/** A league's name, or its platform and place in the list until it has been read. */
export function leagueNames(leagues: readonly WatchedOut[]): readonly string[] {
  const seen = new Map<string, number>();
  return leagues.map((l) => {
    if (l.name) return l.name;
    const platform = siteName(l.platform);
    const n = (seen.get(platform) ?? 0) + 1;
    seen.set(platform, n);
    return n === 1 ? `${platform} league` : `${platform} league ${n}`;
  });
}

function Leagues(props: {
  readonly page: AlertSettingsProps;
  readonly settings: Settings;
  readonly status: AlertsOut;
}): JSX.Element {
  const { status, settings, page } = props;
  const { change, send } = settings;
  const leagues = status.leagues ?? [];
  const names = leagueNames(leagues);
  const all = status.allLeagues === true;
  const leftOut = status.leftOut ?? [];
  return (
    <>
      <h3>{LEAGUES_HEAD}</h3>
      <Box
        id="all"
        settings={settings}
        label={ALL_LABEL}
        note={ALL_NOTE}
        checked={all}
        onChange={(next) =>
          change(
            () => send("all", allBody(sleeperName(page.storage), next, status.allWaivers ?? false)),
            { box: { key: "all", on: next } },
          )
        }
      />
      {all &&
        sleeperName(page.storage) === "" &&
        !leagues.some((l) => l.platform === "sleeper") && <p class="ots-meaning">{SLEEPER_NOTE}</p>}
      {all && leagues.some((l) => l.platform === "yahoo") && (
        <p class="ots-meaning">{YAHOO_BY_HAND}</p>
      )}
      {leagues.length === 0 && <p class="ots-meaning">{NO_LEAGUE}</p>}
      {leagues.length > 0 && <p class="ots-meaning">Untick a league to leave it out.</p>}
      {leagues.map((league, i) => {
        const key = `${league.platform}-${league.leagueId}`;
        return (
          <Box
            key={key}
            id={key}
            settings={settings}
            label={names[i] ?? ""}
            checked={!league.muted}
            onChange={(next) =>
              change(
                () =>
                  send("leagues/leave", {
                    platform: league.platform,
                    leagueId: league.leagueId,
                    out: !next,
                  }),
                { box: { key, on: next } },
              )
            }
          />
        );
      })}
      {all && leftOut.length > 0 && (
        <p class="ots-meaning">{LEFT_OUT + leftOut.map((l) => l.name).join(", ")}.</p>
      )}
    </>
  );
}

/** Which buttons the card shows; not known while it loads. */
function shownAs(view: View | "loading" | null): string | undefined {
  if (view === "loading") return undefined;
  if (view === null) return "unread";
  if (view.unsure) return "unsure";
  return `${view.device !== null} ${view.status.devices > 0}`;
}

export function AlertSettings(props: AlertSettingsProps): JSX.Element {
  const settings = useSettings(props);
  const { view, note, pressed, busy, retry } = settings;
  const card = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const ready = view !== "loading";
  // "Turn on", "Turn off" and "Try again" go away once they have worked.
  useHeadingOnNew(shownAs(view), heading);
  useEffect(() => {
    // The card arrives after the page, so the browser can't find `#alerts` by itself.
    if (ready && location.hash === "#alerts") card.current?.scrollIntoView();
  }, [ready]);
  return (
    <section class="ots-card ota-alerts" id="alerts" aria-labelledby="ota-alerts" ref={card}>
      <h2 id="ota-alerts" ref={heading}>
        Phone alerts
      </h2>
      {view === "loading" && <p class="ots-status">Loading…</p>}
      {view === null && (
        <>
          <p>{UNREAD}</p>
          <Button busy={false} onPress={retry}>
            Try again
          </Button>
        </>
      )}
      {view !== "loading" && view !== null && !view.status.available && (
        <p>{view.status.reason ?? "Phone alerts are not set up."}</p>
      )}
      {view !== "loading" && view !== null && view.status.available && (
        <>
          <ThisPhone page={props} settings={settings} view={view} />
          <IconNumber page={props} settings={settings} view={view} />
          {(view.device !== null || view.status.devices > 0) && (
            <>
              <h3>What to send</h3>
              <Kinds storage={props.storage} settings={settings} status={view.status} />
              <Leagues page={props} settings={settings} status={view.status} />
            </>
          )}
          <Messages serverUrl={props.serverUrl} fetch={props.fetch} token={props.token} />
        </>
      )}
      <div role="status">
        {busy && pressed !== null ? <p class="ots-meaning">Saving…</p> : null}
        {note !== null && <p class="ots-meaning">{note}</p>}
      </div>
    </section>
  );
}

/** The card with this window's own push support, which the account page doesn't load first. */
export function AccountAlerts(props: Omit<AlertSettingsProps, "browser">): JSX.Element {
  const browser = useMemo(() => pushBrowser(window), []);
  return <AlertSettings {...props} browser={browser} />;
}
