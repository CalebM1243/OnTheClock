/**
 * How an ESPN league gets here, for someone who has none yet. ESPN shares a private league
 * with nobody but the person's own browser, so the extension reads it, once, on a computer.
 * On a computer: the three steps, in order, and the page looks again by itself each time
 * the person comes back to it. On a phone, the one step is sending the link to a computer.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { EXTENSION_PAGE, isPhone, needsChrome, shareLink, type ShareDeps } from "../getext/load";
import { NeedsChrome } from "../getext/NeedsChrome";
import { isBetweenSeasons } from "./kickoff";
import { platformLink } from "./platform-link";

/** Coming back to the page asks again, but not more often than this. */
const LOOK_EVERY_MS = 5_000;

export function onPhone(): boolean {
  if (typeof navigator === "undefined" || typeof matchMedia !== "function") return false;
  return isPhone(navigator.userAgent, matchMedia("(pointer: coarse)").matches);
}

function inOtherBrowser(): boolean {
  return typeof navigator !== "undefined" && needsChrome(navigator.userAgent, onPhone());
}

/** This browser's own way to copy a link, if it has one. */
function copier(): ((text: string) => Promise<void>) | undefined {
  return typeof navigator.clipboard?.writeText === "function"
    ? (text: string) => navigator.clipboard.writeText(text)
    : undefined;
}

/** February to September. */
const renewalMonth = (day: Date): boolean => day.getMonth() >= 1 && day.getMonth() <= 8;

/** In January there is nothing to hurry for. From February {@link NotRenewed} has the
 * line to say instead: never both. */
function NoHurry(props: { readonly now: number }): JSX.Element | null {
  if (!isBetweenSeasons(props.now) || renewalMonth(new Date(props.now))) return null;
  return (
    <p class="otl-note">
      The season is over, so there is no hurry. Set this up now to look back, or before your next
      draft.
    </p>
  );
}

/** Before a league is renewed, ESPN's site asks for a season that doesn't exist yet, so
 * last season's has to be asked for. Shown from February to September, while no league of
 * this season has been found. */
export function NotRenewed(props: {
  readonly leagueId: string | null;
  readonly now: number;
}): JSX.Element | null {
  const today = new Date(props.now);
  if (!renewalMonth(today)) return null;
  const page = props.leagueId === null ? null : platformLink("espn", props.leagueId);
  return (
    <p class="otl-note">
      {page === null ? (
        "Not renewed yet? On ESPN, pick last season on your league's page."
      ) : (
        <>
          Not renewed yet?{" "}
          <a href={`${page}&seasonId=${today.getFullYear() - 1}`} target="_blank" rel="noopener">
            Open last season's league on ESPN
          </a>
        </>
      )}
    </p>
  );
}

/** Asks again when the person comes back to the page. */
export function useLookOnReturn(onLook: () => void): void {
  const look = useRef(onLook);
  look.current = onLook;
  useEffect(() => {
    let last = Date.now();
    const back = (): void => {
      if (document.visibilityState !== "visible" || Date.now() - last < LOOK_EVERY_MS) return;
      last = Date.now();
      look.current();
    };
    document.addEventListener("visibilitychange", back);
    window.addEventListener("focus", back);
    return () => {
      document.removeEventListener("visibilitychange", back);
      window.removeEventListener("focus", back);
    };
  }, []);
}

/** The one step left for someone whose league came from the extension before. */
function OpenStep(): JSX.Element {
  return (
    <li>
      <strong>Open your league on ESPN</strong>
      <span>Your team or the league home. A few seconds later it is here too.</span>
    </li>
  );
}

function Steps(props: {
  readonly phone: boolean;
  /** Safari or Firefox: the button to get the extension is not the thing to press. */
  readonly other: boolean;
}): JSX.Element {
  return (
    <ol class="otl-set-steps">
      <li>
        <strong>Get the Chrome extension</strong>
        <span>It takes about two minutes, once.</span>
        {props.phone ? null : (
          <a
            class="ot-btn"
            data-kind={props.other ? undefined : "primary"}
            href={EXTENSION_PAGE}
            target="_blank"
            rel="noopener"
          >
            Get the extension
          </a>
        )}
      </li>
      <li>
        <strong>Sign in to it</strong>
        <span>With the same Google account as here.</span>
      </li>
      <OpenStep />
    </ol>
  );
}

/** The last step alone, and the full steps a tap away for another computer. */
function Returning(props: { readonly phone: boolean; readonly other: boolean }): JSX.Element {
  const [all, setAll] = useState(false);
  if (all) return <Steps phone={props.phone} other={props.other} />;
  return (
    <>
      <ol class="otl-set-steps">
        <OpenStep />
      </ol>
      <button type="button" class="ot-btn" data-kind="quiet" onClick={() => setAll(true)}>
        Set up another computer
      </button>
    </>
  );
}

/** This browser's own ways to pass a link on. */
export function sharing(): Pick<ShareDeps, "share" | "copy"> {
  return {
    share:
      typeof navigator.share === "function"
        ? (data: { title: string; url: string }) => navigator.share(data)
        : undefined,
    copy:
      typeof navigator.clipboard?.writeText === "function"
        ? (text: string) => navigator.clipboard.writeText(text)
        : undefined,
  };
}

/** Passes the extension page's link on, and says how that went. */
function SendLink(): JSX.Element {
  const [said, setSaid] = useState("");
  return (
    <>
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        onClick={() => {
          void shareLink({ url: `${location.origin}${EXTENSION_PAGE}`, ...sharing() }).then(
            setSaid,
          );
        }}
      >
        Send the link to my computer
      </button>
      <p class="otl-start-said" role="status">
        {said}
      </p>
    </>
  );
}

function SendToComputer(props: { readonly returning: boolean }): JSX.Element {
  return (
    <>
      <p class="otl-start-say">
        {props.returning ? (
          <>
            <strong>Open your league on your computer.</strong> Then it is on this phone too.
          </>
        ) : (
          <>
            <strong>ESPN needs a computer, once.</strong> After that your league is on this phone
            too.
          </>
        )}
      </p>
      <SendLink />
    </>
  );
}

export function EspnSteps(props: {
  readonly onLook: () => void;
  /** This browser has had an ESPN league before: the extension is set up. */
  readonly returning?: boolean;
  /** Tests say which; the browser's own answer by default. */
  readonly phone?: boolean;
  /** Tests say which: Safari or Firefox on a computer. */
  readonly chrome?: boolean;
  /** The ESPN league used here last, for the way to last season. */
  readonly lastLeague?: string | null;
  readonly now?: number | undefined;
}): JSX.Element {
  const returning = props.returning === true;
  const phone = props.phone ?? onPhone();
  const other = !phone && (props.chrome ?? inOtherBrowser());
  useLookOnReturn(props.onLook);
  const now = props.now ?? Date.now();
  return (
    <div class="otl-espn">
      <NoHurry now={now} />
      {phone ? <SendToComputer returning={returning} /> : null}
      {phone ? <h3>On the computer</h3> : null}
      {other ? (
        <NeedsChrome
          class="otl-needs-chrome"
          url={`${location.origin}/app/league/#lineup/espn`}
          copy={copier()}
        />
      ) : null}
      {returning ? (
        <Returning phone={phone} other={other} />
      ) : (
        <Steps phone={phone} other={other} />
      )}
      <NotRenewed leagueId={props.lastLeague ?? null} now={now} />
      <p class="otl-espn-look">
        <span>{phone ? "Done on the computer?" : "This page looks again when you come back."}</span>
        <button type="button" class="ot-btn" onClick={props.onLook}>
          Look again
        </button>
      </p>
    </div>
  );
}
