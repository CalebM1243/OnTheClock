/** A page's last good answer, kept on this device and shown at once while the new one is read
 * (#2272). Kept as the League pages' answers are (league/last-answer.ts): marked with whose it
 * is, and cleared at sign-out. For answers that are no league's own. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { sinceText } from "../core/clock";
import { has } from "../core/has";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { seenMark } from "../league/choice";
import { keepAnswer, lastAnswer, type AnswerId } from "../league/last-answer";
import { accountMark, probeAccount } from "./account-probe";
import { AgainButton } from "./AgainButton";

/** Older than this, an answer isn't shown: a season's tables change each game day. */
export const KEPT_FOR_MS = 24 * 3_600_000;

type Answer<T> =
  | { readonly kind: "ok"; readonly value: T }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export interface Kept {
  /** When the answer on screen was kept; absent when the page didn't open on one. */
  readonly since?: number;
  readonly state?: "checking" | "lost" | "current";
}

/** `null` while there is nothing to show. */
export type Shown<T> = (Answer<T> & Kept) | null;

interface Asking<T> {
  readonly storage: TextStore;
  readonly token: string;
  /** The kind of answer, such as "standings". */
  readonly what: string;
  readonly check: (value: unknown) => value is T;
  readonly read: () => Promise<Answer<T>>;
  /** Anything that means: read again. */
  readonly again: readonly unknown[];
}

function idOf(token: string, what: string): AnswerId | null {
  const who = token !== "" ? seenMark(token) : accountMark();
  if (who === null) return null;
  return { what: `page-${what}`, platform: "sleeper", league: "", username: null, who };
}

/** Settles once the server has said whose Google session this is; `null` when that is already
 * known. Until then nothing can be looked up or kept: with a Google sign-in there is no key
 * here to know the owner by. */
function ownerAsked(token: string): Promise<unknown> | null {
  return token !== "" || accountMark() !== null ? null : probeAccount();
}

export function useKept<T>(asking: Asking<T>): Shown<T> {
  const { storage, token, what, check, read, again } = asking;
  const [shown, setShown] = useState<Shown<T>>(null);
  useEffect(() => {
    let live = true;
    let arrived = false;
    let before: Shown<T> = null;
    const wait = ownerAsked(token);
    const open = (): void => {
      const id = idOf(token, what);
      const kept = id === null ? null : lastAnswer(storage, id, KEPT_FOR_MS, Date.now(), check);
      before = kept === null ? null : { kind: "ok", value: kept.body, since: kept.savedAt };
      setShown(before === null ? null : { ...before, state: "checking" });
    };
    if (wait === null) open();
    else {
      setShown(null);
      void wait.then(() => {
        if (live && !arrived) open();
      });
    }
    void read().then(async (got) => {
      arrived = true;
      if (!live) return;
      if (got.kind === "problem") {
        if (wait !== null) {
          await wait;
          if (!live) return;
          if (before === null) open();
        }
        setShown(before === null ? got : { ...before, state: "lost" });
        return;
      }
      if (got.kind === "ok" && before !== null)
        setShown({ ...got, since: Date.now(), state: "current" });
      else setShown(got);
      if (got.kind !== "ok") return;
      if (wait !== null) await wait;
      const id = idOf(token, what);
      // Signed out in another tab meanwhile: nothing of theirs goes back on the device.
      const stillTheirs = token === "" || loadRemembered(storage).token === token;
      if (id !== null && stillTheirs) keepAnswer(storage, id, got.value, Date.now());
    });
    return () => {
      live = false;
    };
  }, again);
  return shown;
}

/** The script that drew the page. Its name changes with any change to the page's code, so an
 * answer another version kept, in a shape this one may not draw, is left alone. */
function buildMark(): string {
  if (typeof document === "undefined") return "";
  return document.querySelector("script[type=module][src]")?.getAttribute("src") ?? "";
}

interface Stamped<L> {
  readonly build: string;
  readonly got: L;
}

interface Question<L> {
  readonly storage: TextStore;
  readonly token: string;
  /** The page, such as "rankings". */
  readonly what: string;
  /** Everything else the answer depends on (a league, the weeks asked): another question
   * never gets this one's answer. */
  readonly of?: string;
  /** How old a kept answer may be shown. */
  readonly keptFor?: number;
  /** Ask nothing yet. */
  readonly waiting?: boolean;
  readonly read: () => Promise<L>;
  /** Anything more that means: read again. */
  readonly again?: readonly unknown[];
}

/** As `useKept`, for a page that keeps its loader's own answers: one of kind "ok" is kept,
 * whole, and shown at once next time. It needs no check of each field (see `buildMark`). */
export function useLast<L extends { readonly kind: string }>(
  asking: Question<L>,
): { readonly loaded: L | null; readonly kept: Kept } {
  const { storage, token, what, of = "", keptFor = KEPT_FOR_MS, waiting = false } = asking;
  const [shown, setShown] = useState<{ key: string; loaded: L | null; kept: Kept } | null>(null);
  const key = JSON.stringify([what, of, token]);
  useEffect(() => {
    if (waiting) return undefined;
    let live = true;
    let arrived = false;
    let before: { loaded: L; since: number } | null = null;
    const wait = ownerAsked(token);
    const idNow = (): AnswerId | null => {
      const who = idOf(token, what);
      return who === null ? null : { ...who, league: of };
    };
    const check = (value: unknown): value is Stamped<L> =>
      has(value, ["build", "got"]) && (value as Stamped<L>).build === buildMark();
    const show = (loaded: L | null, kept: Kept): void => setShown({ key, loaded, kept });
    const open = (): void => {
      const id = idNow();
      const found = id === null ? null : lastAnswer(storage, id, keptFor, Date.now(), check);
      before = found === null ? null : { loaded: found.body.got, since: found.savedAt };
      if (before === null) show(null, {});
      else show(before.loaded, { since: before.since, state: "checking" });
    };
    if (wait === null) open();
    else {
      show(null, {});
      void wait.then(() => {
        if (live && !arrived) open();
      });
    }
    void asking.read().then(async (got) => {
      arrived = true;
      if (!live) return;
      if (got.kind !== "ok" && got.kind !== "needs-key") {
        if (wait !== null) {
          await wait;
          if (!live) return;
          if (before === null) open();
        }
        if (before === null) show(got, {});
        else show(before.loaded, { since: before.since, state: "lost" });
        return;
      }
      show(
        got,
        got.kind === "ok" && before !== null ? { since: Date.now(), state: "current" } : {},
      );
      if (got.kind !== "ok") return;
      if (wait !== null) await wait;
      const id = idNow();
      // Signed out in another tab meanwhile: nothing of theirs goes back on the device.
      const stillTheirs = token === "" || loadRemembered(storage).token === token;
      if (id !== null && stillTheirs)
        keepAnswer(storage, id, { build: buildMark(), got }, Date.now());
    });
    return () => {
      live = false;
    };
  }, [key, waiting, ...(asking.again ?? [])]);
  // Never another question's answer, not even for the moment before the effect runs.
  return shown?.key === key ? shown : { loaded: null, kept: {} };
}

/** The line that says how old the page is. It stays once the new answer is in, so nothing
 * under it moves. */
export function KeptLine(props: {
  readonly shown: Kept;
  /** What could not be had: "the standings". */
  readonly what: string;
  readonly onRetry: () => void;
}): JSX.Element | null {
  const { since, state } = props.shown;
  if (since === undefined || state === undefined) return null;
  const at = sinceText(since, Date.now());
  if (state === "lost") {
    return (
      <div class="otl-note otl-freshness" role="alert">
        <p>
          We couldn't read {props.what} just now. This is from {at}.
        </p>
        <AgainButton what={props.what} onClick={props.onRetry} />
      </div>
    );
  }
  return (
    <p class="otl-note otl-freshness" role="status">
      {state === "checking" ? `From ${at}. Checking for newer.` : `Up to date. Checked at ${at}.`}
    </p>
  );
}
