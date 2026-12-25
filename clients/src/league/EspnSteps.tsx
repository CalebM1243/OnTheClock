/**
 * How an ESPN league gets here, for someone who has none yet. ESPN shares a private league
 * with nobody but the person's own browser, so the extension reads it, once, on a computer.
 * On a computer: the three steps, in order, and the page looks again by itself each time
 * the person comes back to it. On a phone, the one step is sending the link to a computer.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { EXTENSION_PAGE, isPhone, needsChrome, shareLink } from "../getext/load";
import { NeedsChrome } from "../getext/NeedsChrome";
import { isBetweenSeasons } from "./kickoff";
import { platformLink } from "./platform-link";

/** Coming back to the page asks again, but not more often than this. */
const LOOK_EVERY_MS = 5_000;

function onPhone(): boolean {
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

function useLookOnReturn(onLook: () => void): void {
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
      <li>
        <strong>Open your league on ESPN</strong>
        <span>Your team or the league home. A few seconds later it is here too.</span>
      </li>
    </ol>
  );
}

function SendToComputer(): JSX.Element {
  const [said, setSaid] = useState("");
  const share =
    typeof navigator.share === "function"
      ? (data: { title: string; url: string }) => navigator.share(data)
      : undefined;
  const copy = copier();
  return (
    <>
      <p class="otl-start-say">
        <strong>ESPN needs a computer, once.</strong> After that your league is on this phone too.
      </p>
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        onClick={() => {
          void shareLink({ url: `${location.origin}${EXTENSION_PAGE}`, share, copy }).then(setSaid);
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

export function EspnSteps(props: {
  readonly onLook: () => void;
  /** Tests say which; the browser's own answer by default. */
  readonly phone?: boolean;
  /** Tests say which: Safari or Firefox on a computer. */
  readonly chrome?: boolean;
  /** The ESPN league used here last, for the way to last season. */
  readonly lastLeague?: string | null;
  readonly now?: number | undefined;
}): JSX.Element {
  const phone = props.phone ?? onPhone();
  const other = !phone && (props.chrome ?? inOtherBrowser());
  useLookOnReturn(props.onLook);
  const now = props.now ?? Date.now();
  return (
    <div class="otl-espn">
      <NoHurry now={now} />
      {phone ? <SendToComputer /> : null}
      {phone ? <h3>On the computer</h3> : null}
      {other ? (
        <NeedsChrome
          class="otl-needs-chrome"
          url={`${location.origin}/app/league/#lineup/espn`}
          copy={copier()}
        />
      ) : null}
      <Steps phone={phone} other={other} />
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
