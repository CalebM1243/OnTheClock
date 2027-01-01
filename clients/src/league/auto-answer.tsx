/**
 * The trade answer that comes by itself (issue #3092): a question is sent once the sides
 * have been still for a moment, the last ten answers are kept by their players so none is
 * asked twice, and a late answer to an older question is never shown.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

export const STILL_MS = 700;
const KEPT = 10;

export interface Auto<T> {
  /** The answer on the page: for these players when `fresh`, else the last good one. */
  readonly result: T | null;
  readonly fresh: boolean;
  /** The last answer was asked for by a tap (an idea, a player added): bring it into view. */
  readonly bring: boolean;
  /** The next change was one tap that asks for the answer: no waiting. */
  readonly hurry: () => void;
  /** After a failure. */
  readonly again: () => void;
}

interface Shown<T> {
  readonly key: string;
  readonly result: T;
  readonly bring: boolean;
}

function remember<T>(kept: Map<string, T>, key: string, result: T): void {
  kept.delete(key);
  kept.set(key, result);
  const oldest = kept.keys().next().value;
  if (kept.size > KEPT && oldest !== undefined) kept.delete(oldest);
}

/** `key`: the question in full, or null while a side still has nobody. */
export function useAuto<T extends { readonly kind: string }>(
  key: string | null,
  ask: () => Promise<T>,
): Auto<T> {
  const kept = useRef(new Map<string, T>());
  const out = useRef(new Set<string>());
  const [shown, setShown] = useState<Shown<T> | null>(null);
  const current = useRef(key);
  current.current = key;
  const hurried = useRef(false);
  const send = (asked: string, bring: boolean): void => {
    if (out.current.has(asked)) return;
    out.current.add(asked);
    void ask().then((result) => {
      out.current.delete(asked);
      if (result.kind === "ok") remember(kept.current, asked, result);
      if (current.current === asked) setShown({ key: asked, result, bring });
    });
  };
  useEffect(() => {
    const bring = hurried.current;
    hurried.current = false;
    if (key === null) {
      setShown(null);
      return;
    }
    const known = kept.current.get(key);
    if (known !== undefined) {
      setShown({ key, result: known, bring });
      return;
    }
    const timer = setTimeout(() => send(key, bring), bring ? 0 : STILL_MS);
    return () => clearTimeout(timer);
  }, [key]);
  const fresh = key !== null && shown?.key === key;
  // A failure is never left up for other players.
  const usable = key !== null && shown !== null && (fresh || shown.result.kind === "ok");
  return {
    result: usable ? shown.result : null,
    fresh,
    bring: fresh && shown.bring,
    hurry: () => {
      hurried.current = true;
    },
    again: () => {
      setShown(null);
      if (key !== null) send(key, false);
    },
  };
}

/** The answer's place: dimmed and out of reach while another is worked out, and said once
 * to a screen reader when it arrives. */
export function AnswerBox(props: {
  readonly stale: boolean;
  /** The answer in a sentence; "" while there is none. */
  readonly said: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { stale } = props;
  return (
    <div class="otl-answer-box" data-stale={stale ? "" : undefined}>
      {stale && props.children !== null && <p class="otl-checking">Checking…</p>}
      <div inert={stale}>{props.children}</div>
      <p class="otl-sr" role="status">
        {props.said}
      </p>
    </div>
  );
}

/** What is picked and the number, in reach while picking: a tap goes to the full answer.
 * After a failure it asks again instead. */
export function AnswerBar(props: {
  readonly line: string;
  /** The number, "Checking…" or "Not checked". */
  readonly figure: string;
  readonly again: (() => void) | null;
}): JSX.Element {
  const go = (): void => {
    const answer = document.querySelector<HTMLElement>(".otl-answer-box .otl-answer");
    answer?.scrollIntoView?.({ block: "start" });
    answer?.focus({ preventScroll: true });
  };
  return (
    <div class="otl-analyze-bar otl-picking">
      <button type="button" class="ot-btn otl-answer-bar" data-analyze onClick={go}>
        <span class="otl-picked">{props.line}</span>{" "}
        <span class="otl-answer-n">{props.figure}</span>
      </button>
      {props.again !== null && (
        <button
          type="button"
          class="ot-btn"
          data-kind="primary"
          onClick={() => {
            props.again?.();
            document.querySelector<HTMLElement>("[data-analyze]")?.focus();
          }}
        >
          Check again
        </button>
      )}
    </div>
  );
}
