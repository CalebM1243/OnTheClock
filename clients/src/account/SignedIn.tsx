/**
 * Where this account is signed in, one line each, and a way to end just one (issue #2313).
 * We keep no browser's name or place: its kind and its dates are all there is.
 */
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import type { AccountDataOut } from "../core/api.gen";
import { dayText, type OneSignedOut } from "./load";

type Entry = AccountDataOut["sessions"][number];
type OneCall = (session: number) => Promise<OneSignedOut>;

/** "today", "yesterday" or the date, by the day. */
export function usedText(iso: string, now: number = Date.now()): string {
  const day = (at: number): string => new Date(at).toISOString().slice(0, 10);
  const used = iso.slice(0, 10);
  if (used === day(now)) return "today";
  return used === day(now - 86_400_000) ? "yesterday" : dayText(iso);
}

function nameOf(entry: Entry): string {
  if (entry.current) return "This browser";
  return entry.kind === "extension" ? "Chrome extension" : "Browser";
}

export function SignedIn(props: {
  readonly sessions: readonly Entry[];
  /** `null`: this page wasn't signed in with Google, so it can end nothing. */
  readonly onOne: OneCall | null;
}): JSX.Element {
  const [ended, setEnded] = useState<readonly number[]>([]);
  const [said, setSaid] = useState<string | null>(null);
  const status = useRef<HTMLParagraphElement>(null);
  // The row and its button are gone: the keyboard goes on from what was said.
  useLayoutEffect(() => {
    if (said !== null) status.current?.focus();
  }, [said, ended]);
  const shown = props.sessions.filter((entry) => !ended.includes(entry.id));
  const done = (entry: Entry, result: OneSignedOut): void => {
    if (result.kind === "done" || result.kind === "gone") {
      setEnded((was) => [...was, entry.id]);
      setSaid(
        result.kind === "done"
          ? "Signed out. Alerts belong to phones, so they didn't change."
          : "That one had already ended.",
      );
    } else {
      setSaid(
        result.kind === "problem"
          ? result.message
          : "You're no longer signed in. Reload the page and sign in again.",
      );
    }
  };
  return (
    <>
      {shown.length === 0 ? (
        <p>Signed in on no browser or extension.</p>
      ) : (
        <>
          <p class="ota-signed">Signed in on:</p>
          <ul class="ota-sessions">
            {shown.map((entry) => (
              <Row
                key={entry.id}
                entry={entry}
                onOne={entry.current ? null : props.onOne}
                onDone={(result) => done(entry, result)}
              />
            ))}
          </ul>
        </>
      )}
      {said !== null && (
        <p class="ots-meaning" role="status" tabIndex={-1} ref={status}>
          {said}
        </p>
      )}
    </>
  );
}

function Row(props: {
  readonly entry: Entry;
  readonly onOne: OneCall | null;
  readonly onDone: (result: OneSignedOut) => void;
}): JSX.Element {
  const { entry, onOne } = props;
  const name = nameOf(entry);
  const since = `since ${dayText(entry.createdAt)}`;
  return (
    <li>
      <span class="ota-session">
        {name}
        <small>{entry.current ? since : `${since}, last used ${usedText(entry.lastUsedAt)}`}</small>
      </span>
      {onOne !== null && (
        <Ask label={`${name}, ${since}`} act={() => onOne(entry.id)} onDone={props.onDone} />
      )}
    </li>
  );
}

/** "Sign out", which asks once, in place. */
function Ask(props: {
  readonly label: string;
  readonly act: () => Promise<OneSignedOut>;
  readonly onDone: (result: OneSignedOut) => void;
}): JSX.Element {
  const [step, setStep] = useState<"idle" | "asking" | "busy">("idle");
  const [kept, setKept] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  // Each step swaps the buttons: the keyboard stays with the one that replaced them.
  useEffect(() => {
    if (step === "asking" || (step === "idle" && kept)) button.current?.focus();
  }, [step, kept]);
  if (step === "idle")
    return (
      <button
        type="button"
        class="ot-btn"
        ref={button}
        aria-label={`Sign out ${props.label}`}
        onClick={() => setStep("asking")}
      >
        Sign out
      </button>
    );
  return (
    <span class="ota-ask">
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        ref={button}
        disabled={step === "busy"}
        aria-label={`Yes, sign out ${props.label}`}
        onClick={() => {
          setStep("busy");
          void props.act().then((result) => {
            setStep("idle");
            props.onDone(result);
          });
        }}
      >
        {step === "busy" ? "Signing out…" : "Yes, sign out"}
      </button>
      <button
        type="button"
        class="ot-btn"
        disabled={step === "busy"}
        onClick={() => {
          setKept(true);
          setStep("idle");
        }}
      >
        Keep
      </button>
    </span>
  );
}
