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

function SendToComputer(): JSX.Element {
  const [said, setSaid] = useState("");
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

export function EspnSteps(props: {
  readonly onLook: () => void;
  /** Tests say which; the browser's own answer by default. */
  readonly phone?: boolean;
  /** Tests say which: Safari or Firefox on a computer. */
  readonly chrome?: boolean;
}): JSX.Element {
  const phone = props.phone ?? onPhone();
  const other = !phone && (props.chrome ?? inOtherBrowser());
  useLookOnReturn(props.onLook);
  return (
    <div class="otl-espn">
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
      <p class="otl-espn-look">
        <span>{phone ? "Done on the computer?" : "This page looks again when you come back."}</span>
        <button type="button" class="ot-btn" onClick={props.onLook}>
          Look again
        </button>
      </p>
    </div>
  );
}
