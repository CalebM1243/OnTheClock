/**
 * The account page (`/app/account/`): everything the server keeps for this account,
 * the league drafts they shared (each deletable) and a button that deletes all of it. The privacy notice and the Chrome Web Store's
 * user-data rules promise that a person can do this themselves.
 *
 * Deleting asks the person to type the account's name first (the server checks it
 * too). Afterwards the key this page remembered is forgotten, since it no longer works.
 */
import { useHeadingOnNew } from "../site/AgainButton";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { plainProblem } from "../site/Problem";
import { Problem } from "../site/Problem";
import { Fragment, type JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { GoogleButton } from "../ui/GoogleButton";
import type { AccountDataOut, DeletedOut, ImportedLeagueOut, KeptOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { accountWords } from "../dashboard/front/account-words";
import { startHref, useAccountProbe } from "../site/account-probe";
import type { LeagueFetch } from "../league/load";
import { Icon } from "../site/Icon";
import { PageHeader } from "../site/PageHeader";
import { Loading } from "../league/Loading";
import { forgetOnDevice, signOutHere, STILL_SIGNED_IN } from "../site/sign-out";
import { EXTENSION_PAGE } from "../getext/load";
import { GetExtension, useHasExtension } from "../ui/GetExtension";
import { AlertsLater } from "./AlertsLater";
import { DownloadSection, type DownloadCall } from "./DownloadSection";
import { SiteFooter } from "../ui/SiteNav";
import { ThemeSwitch } from "../ui/ThemeSwitch";
import { LastSeasons } from "./LastSeasons";
import { NewsRow } from "./NewsRow";
import { SignedIn } from "./SignedIn";
import { YahooCard } from "./YahooCard";
import { RecapLinks, type RecapLinksProps } from "./RecapLinks";
import {
  confirms,
  dayText,
  deleteAccount,
  deleteImport,
  loadAccount,
  loadAlerts,
  loadData,
  loadImports,
  signOutOne,
  signOutOthers,
  splitKept,
  type AccountFetch,
  type LoadedAccount,
  type LoadedAlerts,
  type OthersSignedOut,
  type LoadedImports,
} from "./load";

export interface AccountAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: AccountFetch;
  /** For the "Phone alerts" card; without it there is no card. */
  readonly alertsFetch?: LeagueFetch;
}

export function AccountApp(props: AccountAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [loaded, setLoaded] = useState<LoadedAccount | null>(null);
  const [deleted, setDeleted] = useState<DeletedOut | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [signedOut, setSignedOut] = useState(false);

  useEffect(() => {
    if (deleted !== null) return undefined;
    let live = true;
    setLoaded(null);
    void loadAccount(fetch, serverUrl, token).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt, deleted]);

  const { alerts, changed } = useAlerts(props, token, loaded?.kind === "ok" && deleted === null);

  const { stuck, signOut } = useSignOut(storage, () => {
    setToken("");
    setSignedOut(true);
    setAttempt((n) => n + 1);
  });
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setSignedOut(false);
    setToken(key);
    setAttempt((n) => n + 1);
  };
  const onDeleted = (result: DeletedOut): void => {
    // The key no longer works anywhere: don't keep it on this device.
    forgetOnDevice(storage);
    setToken("");
    setDeleted(result);
  };

  const gated = useSignedOut(token, loaded?.kind === "needs-key");
  const what = deleted !== null ? "deleted" : gated ? "sign-in" : "account";
  useKeptPlace(loaded === null ? undefined : what, gated && signedOut);
  if (gated && deleted === null)
    return <Gate loaded={loaded} justSignedOut={signedOut} onKey={useKey} />;
  return (
    <div class="ots-frame">
      <PageHeader page="account" heading="Account" />
      {/* With the account, not before it, so nothing moves under a reader's eye. */}
      {deleted === null && loaded !== null && <NewsRow storage={storage} />}
      {deleted !== null ? (
        <Deleted result={deleted} />
      ) : (
        <>
          {stuck && <StillSignedIn />}
          <Body
            loaded={loaded}
            alerts={alerts}
            settings={alertsCard(props, token, changed)}
            onSignOut={signOut}
            {...ofSignIn(fetch, serverUrl, token)}
            onKey={useKey}
            onRetry={() => setAttempt((n) => n + 1)}
            onDelete={(confirm) => deleteAccount(fetch, serverUrl, token, confirm)}
            onDeleted={onDeleted}
            onDownload={() => loadData(fetch, serverUrl, token)}
            yahoo={<YahooCard serverUrl={serverUrl} fetch={fetch} token={token} />}
            shared={
              <Shared
                serverUrl={serverUrl}
                fetch={fetch}
                token={token}
                onChange={() => setAttempt((n) => n + 1)}
              />
            }
          />
        </>
      )}
      <SiteFooter current="/app/account/" />
    </div>
  );
}

/** Ending other sign-ins takes a Google one: with an access key, neither is offered. */
function ofSignIn(fetch: AccountFetch, serverUrl: string, token: string) {
  if (token !== "") return { onOthers: null, onOne: null };
  return {
    onOthers: () => signOutOthers(fetch, serverUrl, ""),
    onOne: (session: number) => signOutOne(fetch, serverUrl, "", session),
  };
}

function StillSignedIn(): JSX.Element {
  return (
    <p class="otd-problem" role="alert">
      {STILL_SIGNED_IN}
    </p>
  );
}

/** What can be deleted by itself: shared league drafts, last season's leagues, recap links. */
function Shared(props: RecapLinksProps): JSX.Element {
  const { serverUrl, fetch, token, onChange } = props;
  return (
    <>
      <SharedDrafts
        key={token}
        load={() => loadImports(fetch, serverUrl, token)}
        remove={(league) => deleteImport(fetch, serverUrl, token, league)}
        onChange={onChange}
      />
      <LastSeasons key={`last ${token}`} {...props} />
      <RecapLinks {...props} />
    </>
  );
}

/** A button that signs in or out, deletes, or asks again goes away with what it was on: the
 * keyboard goes on from the page's heading. `what` is not known while the account is read. */
function useKeptPlace(what: string | undefined, justSignedOut: boolean): void {
  useHeadingOnNew(what);
  useHeadingOnNew(justSignedOut);
}

/** Sign out, and call `done` only once the session has really ended; `stuck` when it
 * couldn't be, so the page stays as it was and says so. */
function useSignOut(storage: TextStore, done: () => void) {
  const [stuck, setStuck] = useState(false);
  const signOut = (): void => {
    setStuck(false);
    void signOutHere(storage).then((ended) => (ended ? done() : setStuck(true)));
  };
  return { stuck, signOut };
}

/** "Phone alerts", where this browser was handed in. */
function alertsCard(
  { alertsFetch, serverUrl, storage }: AccountAppProps,
  token: string,
  onChange: () => void,
): JSX.Element | undefined {
  return (
    alertsFetch && (
      <AlertsLater
        key={token}
        serverUrl={serverUrl}
        fetch={alertsFetch}
        storage={storage}
        token={token}
        onChange={onChange}
      />
    )
  );
}

/** The sign-in screen: nobody is signed in here. */
function Gate(props: {
  readonly loaded: LoadedAccount | null;
  readonly justSignedOut: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const { loaded } = props;
  return (
    <SignInPage
      page="account"
      wrongKey={loaded?.kind === "needs-key" && loaded.wrongKey}
      onKey={props.onKey}
      current="/app/account/"
      {...(props.justSignedOut ? { note: "You're signed out." } : {})}
    />
  );
}

/** Whether phone alerts are on for the account, read once the account itself has loaded. */
function useAlerts(
  props: AccountAppProps,
  token: string,
  wanted: boolean,
): { alerts: LoadedAlerts | null; changed: () => void } {
  const [changes, setChanges] = useState(0);
  const { serverUrl, fetch } = props;
  const [alerts, setAlerts] = useState<LoadedAlerts | null>(null);
  useEffect(() => {
    if (!wanted) {
      setAlerts(null);
      return undefined;
    }
    let live = true;
    void loadAlerts(fetch, serverUrl, token).then((result) => {
      if (live) setAlerts(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, wanted, changes]);
  return { alerts, changed: () => setChanges((n) => n + 1) };
}

function Body(props: {
  readonly loaded: LoadedAccount | null;
  readonly alerts: LoadedAlerts | null;
  readonly settings: JSX.Element | undefined;
  readonly onSignOut: () => void;
  readonly onOthers: (() => ReturnType<typeof signOutOthers>) | null;
  readonly onOne: OneCall | null;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  readonly onDelete: DeleteCall;
  readonly onDeleted: (result: DeletedOut) => void;
  readonly onDownload: DownloadCall;
  readonly yahoo: JSX.Element;
  readonly shared: JSX.Element;
}): JSX.Element | null {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="card">Loading your account…</Loading>;
  if (loaded.kind === "ok")
    return (
      <Account
        data={loaded.data}
        alerts={props.alerts}
        settings={props.settings}
        onSignOut={props.onSignOut}
        onOthers={props.onOthers}
        onOne={props.onOne}
        onDelete={props.onDelete}
        onDeleted={props.onDeleted}
        onDownload={props.onDownload}
        yahoo={props.yahoo}
        shared={props.shared}
      />
    );
  if (loaded.kind === "needs-key") return null; // the page draws the sign-in gate
  if (loaded.kind === "no-account")
    return (
      <div class="ots-card">
        <h2>No account here</h2>
        <p>
          This page is using the operator's shared key, which isn't anyone's account, so there is
          nothing of yours to show or delete. Sign in with your own account to see it.
        </p>
        <GoogleLink />
      </div>
    );
  return <Problem page what="your account" message={loaded.message} onRetry={props.onRetry} />;
}

type DeleteCall = (confirm: string) => ReturnType<typeof deleteAccount>;
type OneCall = (session: number) => ReturnType<typeof signOutOne>;

function Account(props: {
  readonly data: AccountDataOut;
  readonly alerts: LoadedAlerts | null;
  readonly settings: JSX.Element | undefined;
  readonly onSignOut: () => void;
  readonly onOthers: (() => ReturnType<typeof signOutOthers>) | null;
  readonly onOne: OneCall | null;
  readonly onDelete: DeleteCall;
  readonly onDeleted: (result: DeletedOut) => void;
  readonly onDownload: DownloadCall;
  readonly yahoo: JSX.Element;
  readonly shared: JSX.Element;
}): JSX.Element {
  const { data } = props;
  return (
    <div class="ots-page ots-cards2">
      <YourAccount data={data} onSignOut={props.onSignOut} />
      {props.settings}
      <OnYourDevices
        data={data}
        alerts={props.alerts}
        onOthers={props.onOthers}
        onOne={props.onOne}
      />
      <Colors />
      <TheAdvice />
      {/* Room for a later card (#1192). */}
      <div class="ota-slot" data-slot="after-devices" />
      <WhatWeKeep data={data} />
      {props.yahoo}
      {props.shared}
      <DownloadSection onDownload={props.onDownload} />
      <DeleteSection name={data.name} onDelete={props.onDelete} onDeleted={props.onDeleted} />
    </div>
  );
}

/** The color switch on a phone, where the footer leaves its copy out. */
function Colors(): JSX.Element {
  return (
    <section class="ots-card ota-colors" aria-labelledby="ota-colors">
      <h2 id="ota-colors">Colors</h2>
      <ThemeSwitch idPrefix="account" />
    </section>
  );
}

/** The way to the pages about how the advice did, which are not in the menu. */
function TheAdvice(): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="ota-advice">
      <h2 id="ota-advice">How good is the advice?</h2>
      <p>We replayed real past drafts with it.</p>
      <p>
        <a class="ot-btn" href="/app/stats/">
          How it did
        </a>{" "}
        <a class="ot-btn" href="/app/strategies/">
          Strategies
        </a>
      </p>
    </section>
  );
}

/** Who you are, how you sign in, and the way out. Always the first card. */
function YourAccount(props: {
  readonly data: AccountDataOut;
  readonly onSignOut: () => void;
}): JSX.Element {
  const { data } = props;
  const [busy, setBusy] = useState(false);
  return (
    <section class="ots-card" aria-labelledby="ota-you">
      <h2 id="ota-you">Your account</h2>
      <dl class="ota-facts">
        <dt>{data.email !== null ? "Email" : "Account name"}</dt>
        <dd>{data.email ?? data.name}</dd>
        <dt>Signs in with</dt>
        <dd>{data.signIn === "google" ? "Google" : "an access key"}</dd>
        <dt>Member since</dt>
        <dd>{dayText(data.createdAt)}</dd>
      </dl>
      <button
        type="button"
        class="ot-btn"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          props.onSignOut();
        }}
      >
        {busy ? "Signing out…" : "Sign out"}
      </button>
      {data.signIn === "key" && (
        <p class="ots-meaning">Signing out also forgets your access key on this device.</p>
      )}
    </section>
  );
}

function phoneAlertsText(alerts: LoadedAlerts | null): string {
  if (alerts === null) return "checking…";
  if (alerts.kind !== "ok") return "couldn't be checked just now";
  if (alerts.devices > 0)
    return `on for ${alerts.devices} ${alerts.devices === 1 ? "phone" : "phones"}`;
  return alerts.available ? "off" : "not available here";
}

/** A way onward, the whole line to tap: what it does, where things stand, and an arrow. */
function DeviceRow(props: {
  readonly href: string;
  readonly label: string;
  readonly note?: string;
}): JSX.Element {
  return (
    <li>
      <a href={props.href}>
        <span>
          {props.label}
          {props.note !== undefined && <small>{props.note}</small>}
        </span>
        <Icon name="chevron-right" size={18} />
      </a>
    </li>
  );
}

/** Where this account is signed in and what else it can be used on. */
function OnYourDevices(props: {
  readonly data: AccountDataOut;
  readonly alerts: LoadedAlerts | null;
  readonly onOthers: (() => ReturnType<typeof signOutOthers>) | null;
  readonly onOne: OneCall | null;
}): JSX.Element {
  // After the others are signed out, only this browser is left.
  const [alone, setAlone] = useState(false);
  const { sessions } = props.data;
  return (
    <section class="ots-card" aria-labelledby="ota-devices">
      <h2 id="ota-devices">On your devices</h2>
      <SignedIn
        sessions={alone ? sessions.filter((one) => one.current) : sessions}
        onOne={props.onOne}
      />
      <ul class="ota-rows">
        <DeviceRow
          href="#alerts"
          label="Choose what you get"
          note={`Phone alerts: ${phoneAlertsText(props.alerts)}`}
        />
        <DeviceRow href={EXTENSION_PAGE} label="Get the Chrome extension" />
        <DeviceRow href="/app/guide/#add-to-phone" label="Put it on your phone" />
      </ul>
      {props.onOthers !== null && (
        <SignOutOthers onOthers={props.onOthers} onDone={() => setAlone(true)} />
      )}
      <p class="ots-meaning">
        On an iPhone, signing out in Safari also signs out the Home Screen app. Access keys and
        connected apps are separate: signing out doesn't change them.
      </p>
    </section>
  );
}

/** "Sign out everywhere else": every other browser and extension, and alerts on every phone.
 * This browser stays signed in. */
function SignOutOthers(props: {
  readonly onOthers: () => Promise<OthersSignedOut>;
  readonly onDone: () => void;
}): JSX.Element {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<OthersSignedOut | null>(null);
  const text =
    result === null
      ? null
      : result.kind === "done"
        ? `Signed out ${result.sessionsEnded} other ${result.sessionsEnded === 1 ? "browser or extension" : "browsers and extensions"} and stopped alerts on ${result.phonesRemoved} ${result.phonesRemoved === 1 ? "phone" : "phones"}. This browser stays signed in.`
        : result.kind === "problem"
          ? result.message
          : "You're no longer signed in. Reload the page and sign in again.";
  return (
    <>
      <p class="ots-meaning">
        Lost a phone, or left yourself signed in somewhere? This signs out every other browser and
        extension and stops alerts on all your phones. This browser stays signed in.
      </p>
      <button
        type="button"
        class="ot-btn"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          void props.onOthers().then((done) => {
            setBusy(false);
            setResult(done);
            if (done.kind === "done") props.onDone();
          });
        }}
      >
        {busy ? "Signing out…" : "Sign out everywhere else"}
      </button>
      {text !== null && (
        <p
          class={result?.kind === "done" ? "ots-meaning" : "otd-problem"}
          role={result?.kind === "done" ? "status" : "alert"}
        >
          {text}
        </p>
      )}
    </>
  );
}

function KeptList(props: { readonly items: readonly KeptOut[] }): JSX.Element {
  return (
    <dl class="ota-facts ota-counts">
      {props.items.map((kept) => (
        <Fragment key={kept.what}>
          <dt>{kept.what}</dt>
          <dd>{kept.count < 0 ? "couldn't be counted just now" : kept.count}</dd>
        </Fragment>
      ))}
    </dl>
  );
}

/** What is kept, closed: one line says how much; open, only what is not 0, and the rest of
 * the full list one more tap away (the privacy notice promises that people can see it all). */
function WhatWeKeep(props: { readonly data: AccountDataOut }): JSX.Element {
  const { kept } = props.data;
  const { shown, empty } = splitKept(kept);
  const failed = shown.filter((k) => k.count < 0).length;
  const holding = shown.length - failed;
  const line =
    holding === 0 && failed === 0
      ? "We keep nothing about you beyond this account."
      : `Besides your account, we keep ${holding} ${holding === 1 ? "kind of thing" : "kinds of things"} about you.${failed > 0 ? " We couldn't check all of them just now." : ""}`;
  return (
    <section class="ots-card" aria-labelledby="ota-kept">
      <h2 id="ota-kept">What we keep about you</h2>
      <p>{line}</p>
      <details class="ota-fold">
        <summary>Show what is kept</summary>
        {shown.length > 0 && <KeptList items={shown} />}
        {empty.length > 0 && (
          <details class="ota-fold">
            <summary>
              {shown.length === 0
                ? `${empty.length} ${empty.length === 1 ? "kind of thing" : "kinds of things"} we could keep, and don't have from you`
                : `${empty.length} more ${empty.length === 1 ? "kind of thing" : "kinds of things"} we could keep, and don't have from you`}
            </summary>
            <KeptList items={empty} />
          </details>
        )}
        <p class="ots-meaning">
          Apps connected to your account, such as Claude, can be seen and disconnected on the{" "}
          <a href="/oauth/connections">connected apps page</a>.
        </p>
        <p class="ots-meaning">
          Your access key and sign-in cookies are never stored, only a fingerprint of them. The{" "}
          <a href="../privacy/">privacy policy</a> says what else is kept and why.
        </p>
      </details>
    </section>
  );
}

function NothingShared(): JSX.Element {
  const has = useHasExtension();
  return (
    <p>
      {has
        ? 'None. To share an ESPN league\'s past drafts, press "Share past drafts" on its ESPN page.'
        : 'None. To share an ESPN league\'s past drafts, open the league on ESPN with the extension and press "Share past drafts".'}
      <GetExtension />
    </p>
  );
}

/** The leagues whose past drafts this account shared, each with a delete button. The
 * server keeps no league names, so they are told apart by seasons and date. */
function SharedDrafts(props: {
  readonly load: () => Promise<LoadedImports>;
  readonly remove: (league: string) => ReturnType<typeof deleteImport>;
  readonly onChange: () => void;
}): JSX.Element {
  const [loaded, setLoaded] = useState<LoadedImports | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    void props.load().then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, []);
  const remove = (league: ImportedLeagueOut): void => {
    setBusy(league.league);
    setProblem(null);
    void props.remove(league.league).then((result) => {
      setBusy(null);
      if (result.kind !== "deleted") {
        setProblem(result.kind === "problem" ? result.message : "Reload the page and sign in.");
        return;
      }
      setLoaded((now) =>
        now?.kind === "ok"
          ? { kind: "ok", leagues: now.leagues.filter((l) => l.league !== league.league) }
          : now,
      );
      props.onChange(); // the counts above
    });
  };
  return (
    <section class="ots-card" aria-labelledby="ota-shared">
      <h2 id="ota-shared">League drafts you shared</h2>
      {loaded === null && <p class="ots-status">Loading…</p>}
      {loaded !== null && loaded.kind !== "ok" && (
        <p class="ots-meaning">
          {loaded.kind === "problem"
            ? plainProblem(loaded.message).sentence
            : "Reload the page and sign in."}
        </p>
      )}
      {loaded?.kind === "ok" && loaded.leagues.length === 0 && <NothingShared />}
      {loaded?.kind === "ok" && loaded.leagues.length > 0 && (
        <ul class="ots-notes">
          {loaded.leagues.map((league) => (
            <li key={league.league}>
              {league.platform === "espn" ? "An ESPN league" : "A league"}:{" "}
              {league.seasons.join(", ")}, saved {dayText(league.addedAt)}.{" "}
              <button type="button" disabled={busy !== null} onClick={() => remove(league)}>
                {busy === league.league ? "Deleting…" : "Delete"}
              </button>
            </li>
          ))}
        </ul>
      )}
      {problem !== null && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}

function DeleteSection(props: {
  readonly name: string;
  readonly onDelete: DeleteCall;
  readonly onDeleted: (result: DeletedOut) => void;
}): JSX.Element {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const ready = confirms(typed, props.name) && !busy;
  const words = accountWords(useAccountProbe()?.signup);
  return (
    <section class="ots-card ota-danger" aria-labelledby="ota-delete">
      <h2 id="ota-delete">Delete your account and data</h2>
      <p>
        This deletes your account, signs you out everywhere (this browser, your phone and the
        extension) and deletes everything listed above. {words.deleting}
      </p>
      <form
        class="otd-setup ota-form"
        onSubmit={(event) => {
          event.preventDefault();
          if (!ready) return;
          setBusy(true);
          setProblem(null);
          void props.onDelete(typed.trim()).then((result) => {
            setBusy(false);
            if (result.kind === "deleted") props.onDeleted(result.result);
            else if (result.kind === "problem") setProblem(result.message);
            else if (result.kind === "needs-key")
              setProblem("You're no longer signed in. Reload the page and sign in again.");
            else setProblem("This key isn't an account, so there is nothing to delete.");
          });
        }}
      >
        <label>
          Type your account name, {props.name}, to confirm
          <input
            name="confirm"
            autocomplete="off"
            spellcheck={false}
            maxLength={64}
            value={typed}
            onInput={(event) => setTyped(event.currentTarget.value)}
          />
        </label>
        {problem !== null && (
          <p class="otd-problem" role="alert">
            {problem}
          </p>
        )}
        <button type="submit" class="ota-delete" disabled={!ready} aria-disabled={!ready}>
          {busy ? "Deleting…" : "Delete my account and data"}
        </button>
      </form>
    </section>
  );
}

function Deleted(props: { readonly result: DeletedOut }): JSX.Element {
  const { result } = props;
  // The button that was pressed is gone, and a live region born with its words is often
  // not read out: the keyboard and a screen reader are taken to the heading instead.
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  // The open door puts people on the list too, so only an invite-only server says so.
  const invited = useAccountProbe()?.signup === "invite";
  return (
    <section class="ots-card" aria-labelledby="ota-done">
      <h2 id="ota-done" ref={heading} tabIndex={-1}>
        Your account is deleted
      </h2>
      <ul class="ots-notes">
        <li>Your account, its name, email and key fingerprint are gone.</li>
        <li>
          {result.sessionsEnded === 0
            ? "No browser or extension was signed in."
            : `${result.sessionsEnded} signed-in ${result.sessionsEnded === 1 ? "browser or extension was" : "browsers and extensions were"} signed out.`}
        </li>
        {result.removed.map((removed) => (
          <li key={removed.what}>
            {removed.what}: {removed.count} deleted.
          </li>
        ))}
        {result.inviteRemoved && invited && <li>Your email is off the invite list.</li>}
        <li>
          The extension on your computer no longer works with this account. Remove it from Chrome if
          you won't use it again.
        </li>
      </ul>
      <p>
        <a class="ot-btn" data-kind="primary" href="/app/">
          Go to the front page
        </a>
      </p>
    </section>
  );
}

/** Google's button, only where the server offers it. */
function GoogleLink(): JSX.Element | null {
  if (useAccountProbe()?.google !== true) return null;
  return <GoogleButton href={startHref("/app/account/")} />;
}
