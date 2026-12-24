/**
 * The account page (`/app/account/`): everything the server keeps for this account,
 * the league drafts they shared (each deletable) and a button that deletes all of it. The privacy notice and the Chrome Web Store's
 * user-data rules promise that a person can do this themselves.
 *
 * Deleting asks the person to type the account's name first (the server checks it
 * too). Afterwards the key this page remembered is forgotten, since it no longer works.
 */
import { plainProblem } from "../site/Problem";
import { Problem } from "../site/Problem";
import { Fragment, type JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AccountDataOut, DeletedOut, ImportedLeagueOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import { useAccountProbe } from "../site/account-probe";
import { PageHeader } from "../site/PageHeader";
import { Loading } from "../league/Loading";
import { clearSavedLeague } from "../site/saved-league";
import { GetExtension } from "../ui/GetExtension";
import { SiteFooter } from "../ui/SiteNav";
import {
  confirms,
  dayText,
  deleteAccount,
  deleteImport,
  loadAccount,
  loadImports,
  type AccountFetch,
  type LoadedAccount,
  type LoadedImports,
} from "./load";

export const SIGN_IN_HREF = `/auth/google/start?${new URLSearchParams({ next: "/app/account/" })}`;

export interface AccountAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: AccountFetch;
}

export function AccountApp(props: AccountAppProps): JSX.Element {
  const { serverUrl, storage, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [loaded, setLoaded] = useState<LoadedAccount | null>(null);
  const [deleted, setDeleted] = useState<DeletedOut | null>(null);
  const [attempt, setAttempt] = useState(0);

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

  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setAttempt((n) => n + 1);
  };
  const onDeleted = (result: DeletedOut): void => {
    // The key no longer works anywhere: don't keep it on this device.
    saveRemembered(storage, { ...loadRemembered(storage), token: "" });
    clearSavedLeague(storage);
    setToken("");
    setDeleted(result);
  };

  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Account" />
      {deleted !== null ? (
        <Deleted result={deleted} />
      ) : (
        <Body
          loaded={loaded}
          onKey={useKey}
          onRetry={() => setAttempt((n) => n + 1)}
          onDelete={(confirm) => deleteAccount(fetch, serverUrl, token, confirm)}
          onDeleted={onDeleted}
          shared={
            <SharedDrafts
              key={token}
              load={() => loadImports(fetch, serverUrl, token)}
              remove={(league) => deleteImport(fetch, serverUrl, token, league)}
              onChange={() => setAttempt((n) => n + 1)}
            />
          }
        />
      )}
      <p class="ota-links">
        <a href="../privacy/">Privacy policy</a>
        <a href="../terms/">Terms of use</a>
      </p>
      <SiteFooter current="/app/account/" />
    </div>
  );
}

function Body(props: {
  readonly loaded: LoadedAccount | null;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  readonly onDelete: DeleteCall;
  readonly onDeleted: (result: DeletedOut) => void;
  readonly shared: JSX.Element;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="card">Loading your account…</Loading>;
  if (loaded.kind === "ok")
    return (
      <Account
        data={loaded.data}
        onDelete={props.onDelete}
        onDeleted={props.onDeleted}
        shared={props.shared}
      />
    );
  if (loaded.kind === "needs-key") return <SignIn wrongKey={loaded.wrongKey} onKey={props.onKey} />;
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

function Account(props: {
  readonly data: AccountDataOut;
  readonly onDelete: DeleteCall;
  readonly onDeleted: (result: DeletedOut) => void;
  readonly shared: JSX.Element;
}): JSX.Element {
  const { data } = props;
  const signedIn = data.sessions.length;
  // Things we hold none of are one line at the end, not a row of zeros each.
  const empty = data.kept.filter((kept) => kept.count === 0).map((kept) => kept.what);
  return (
    <div class="ots-page">
      <section class="ots-card" aria-labelledby="ota-kept">
        <h2 id="ota-kept">What Handcuff keeps about you</h2>
        <dl class="ota-facts">
          <dt>Account name</dt>
          <dd>{data.name}</dd>
          <dt>Signs in with</dt>
          <dd>{data.signIn === "google" ? "Google" : "an access key"}</dd>
          {data.email !== null && (
            <>
              <dt>Email</dt>
              <dd>{data.email}</dd>
            </>
          )}
          <dt>Made</dt>
          <dd>{dayText(data.createdAt)}</dd>
          <dt>Last used</dt>
          <dd>{data.lastSeenAt === null ? "never" : dayText(data.lastSeenAt)}</dd>
          <dt>Signed in on</dt>
          <dd>
            {signedIn === 0
              ? "no browser or extension"
              : `${signedIn} ${signedIn === 1 ? "browser or extension" : "browsers and extensions"}`}
          </dd>
          {data.kept
            .filter((kept) => kept.count !== 0)
            .map((kept) => (
              <Fragment key={kept.what}>
                <dt>{kept.what}</dt>
                <dd>{kept.count < 0 ? "couldn't be counted just now" : kept.count}</dd>
              </Fragment>
            ))}
        </dl>
        {empty.length > 0 && <p class="ots-meaning">Nothing stored for: {empty.join(", ")}.</p>}
        <p class="ots-meaning">
          Your access key and sign-in cookies are never stored, only a fingerprint of them. The{" "}
          <a href="../privacy/">privacy policy</a> says what else is kept and why.
        </p>
      </section>
      {props.shared}
      <DeleteSection name={data.name} onDelete={props.onDelete} onDeleted={props.onDeleted} />
    </div>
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
      {loaded?.kind === "ok" && loaded.leagues.length === 0 && (
        <p>
          None. To share an ESPN league's past drafts, open the league on ESPN with the extension
          and press "Share past drafts".
          <GetExtension />
        </p>
      )}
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
  return (
    <section class="ots-card ota-danger" aria-labelledby="ota-delete">
      <h2 id="ota-delete">Delete your account and data</h2>
      <p>
        This deletes your account, signs you out everywhere (this browser, your phone and the
        extension) and deletes everything listed above. Your email comes off the invite list, so
        coming back takes a new invite. It can't be undone.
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
  return (
    <section class="ots-card" aria-labelledby="ota-done" role="status">
      <h2 id="ota-done">Your account is deleted</h2>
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
        {result.inviteRemoved && <li>Your email is off the invite list.</li>}
        <li>
          The extension on your computer no longer works with this account. Remove it from Chrome if
          you won't use it again.
        </li>
      </ul>
    </section>
  );
}

/** Google's button, only where the server offers it. */
function GoogleLink(): JSX.Element | null {
  if (useAccountProbe()?.google !== true) return null;
  return (
    <a class="otd-google" href={SIGN_IN_HREF}>
      Sign in with Google
    </a>
  );
}

function SignIn(props: {
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  // Google's button only where the server offers it; the key form is there at once.
  const google = useAccountProbe()?.google === true;
  return (
    <form
      class="otd-setup"
      onSubmit={(event) => {
        event.preventDefault();
        const key = value.trim();
        if (key !== "") props.onKey(key);
      }}
    >
      <p>Sign in to see what Handcuff keeps about you, or to delete it.</p>
      <GoogleLink />
      <label>
        {google ? "Or use your access key" : "Your access key"}
        <input
          name="key"
          type="password"
          autocomplete="off"
          maxLength={512}
          value={value}
          onInput={(event) => setValue(event.currentTarget.value)}
        />
      </label>
      {props.wrongKey && (
        <p class="otd-problem" role="alert">
          That key didn't work. Check you copied all of it (it starts with otc_), or ask the person
          who invited you for a new one.
        </p>
      )}
      <button type="submit">Show my account</button>
    </form>
  );
}
