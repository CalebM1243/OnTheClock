/**
 * "See your league" on the front page: a box for a Sleeper username, and under it the
 * visitor's own league drawn from Sleeper's public numbers, before any account. The box is
 * part of the front page; the card and everything that reads Sleeper is fetched only when
 * somebody asks (peek-card.tsx), so a visitor who never does pays a few hundred bytes.
 */
import type { ComponentChildren, ComponentType, JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { usernameProblem } from "../../core/username";
import { FRONT_PEEK_KEY } from "../../site/saved-league";
import type { TextStore } from "../remembered";
import type { PeekCardProps } from "./peek-card";
import {
  ESPN_TYPED,
  LINK_TYPED,
  PEEK_BUTTON,
  PEEK_FIELD,
  PEEK_LABEL,
  PEEK_PROMISE,
  PEEK_SAMPLE,
} from "./peek-words";

/** What is wrong with what was typed, or null when it can be a Sleeper username. */
export function typedProblem(input: string): string | null {
  const text = input.trim().replace(/^@/, "");
  if (/espn\.com/i.test(text)) return ESPN_TYPED;
  if (/[./]/.test(text) && !text.includes("@")) return LINK_TYPED;
  return usernameProblem(text)?.message ?? null;
}

/** The name a visitor's leagues were last found under here ("" if none, or storage is off). */
export function keptName(store: Pick<TextStore, "getItem">): string {
  try {
    const kept = store.getItem(FRONT_PEEK_KEY) ?? "";
    return /^[A-Za-z0-9_]{1,40}$/.test(kept) ? kept : "";
  } catch {
    return "";
  }
}

function keepName(store: TextStore, name: string): void {
  try {
    store.setItem(FRONT_PEEK_KEY, name.slice(0, 40));
  } catch {
    // Blocked or full storage: the League page asks for the name again.
  }
}

type Card = ComponentType<PeekCardProps>;
const loadCard = (): Promise<Card> => import("./peek-card").then((piece) => piece.PeekCard);

/** The username field and its button. */
function Row(props: {
  readonly typed: string;
  readonly busy: boolean;
  readonly onTyped: (typed: string) => void;
}): JSX.Element {
  return (
    <div class="otf-peek-row">
      <input
        id="otf-peek-name"
        name="sleeper-username"
        type="text"
        value={props.typed}
        placeholder={PEEK_FIELD}
        aria-describedby="otf-peek-promise"
        autocomplete="off"
        autocapitalize="none"
        autocorrect="off"
        spellcheck={false}
        enterkeyhint="go"
        maxLength={80}
        onInput={(event) => {
          props.onTyped(event.currentTarget.value);
        }}
      />
      <button type="submit" class="otf-primary" aria-busy={props.busy}>
        {PEEK_BUTTON}
      </button>
    </div>
  );
}

/** The sample's button goes away once the sample is up: the keyboard goes to the card. */
function useFocusSample(asked: unknown, card: unknown) {
  const box = useRef<HTMLDivElement>(null);
  // Set by the button.
  const toCard = useRef(false);
  useLayoutEffect(() => {
    if (!toCard.current || asked !== null || card === null) return;
    toCard.current = false;
    const shown = box.current?.querySelector<HTMLElement>(".otp");
    if (!shown) return;
    shown.tabIndex = -1;
    shown.focus({ preventScroll: true });
  }, [asked, card]);
  return { box, toCard };
}

export function Peek(props: {
  readonly store: TextStore;
  /** A name handed over in the address (the League page's "without an account" link): its
   * league is shown at once. */
  readonly first?: string | undefined;
  /** With `first`, from a shared link: which of their leagues to open on. */
  readonly firstLeague?: string | undefined;
  /** For tests: where the card comes from. */
  readonly load?: () => Promise<Card>;
  /** The page's way in, shown under the card's last words. */
  readonly children?: ComponentChildren;
}): JSX.Element {
  const handed = props.first !== undefined && typedProblem(props.first) === null;
  const [typed, setTyped] = useState(() =>
    handed ? (props.first ?? "").trim().replace(/^@/, "") : keptName(props.store),
  );
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  /** undefined: nothing asked; null: the sample; a string: that username. */
  const [asked, setAsked] = useState<string | null | undefined>(undefined);
  const [card, setCard] = useState<{ readonly Card: Card } | null>(null);

  const { box, toCard } = useFocusSample(asked, card);

  const show = (who: string | null): void => {
    setProblem(null);
    if (card !== null) return void setAsked(who);
    setBusy(true);
    const load = props.load ?? loadCard;
    // Once more on a failed download, then say so.
    void load()
      .catch(load)
      .then(
        (Card) => {
          setCard({ Card });
          setAsked(who);
        },
        () => setProblem("Couldn't load. Your signal may be weak. Try again."),
      )
      .finally(() => setBusy(false));
  };

  useEffect(() => {
    if (handed) show(typed);
  }, []);

  const submit = (event: Event): void => {
    event.preventDefault();
    const wrong = typedProblem(typed);
    if (wrong !== null) return void setProblem(wrong);
    show(typed.trim().replace(/^@/, ""));
  };

  return (
    <div class="otf-peek" ref={box}>
      <form onSubmit={submit} noValidate>
        <label for="otf-peek-name">{PEEK_LABEL}</label>
        <Row typed={typed} busy={busy} onTyped={setTyped} />
        {problem === null ? null : (
          <p class="otf-problem" role="alert">
            {problem}
          </p>
        )}
        <p id="otf-peek-promise" class="otf-peek-promise">
          {PEEK_PROMISE}
        </p>
      </form>
      {card !== null && asked !== undefined ? (
        <card.Card
          username={asked}
          league={props.firstLeague}
          onFound={(name) => keepName(props.store, name)}
        >
          {props.children}
        </card.Card>
      ) : null}
      {asked === null ? null : (
        <button
          type="button"
          class="otf-peek-sample"
          onClick={() => {
            toCard.current = true;
            show(null);
          }}
        >
          {PEEK_SAMPLE}
        </button>
      )}
    </div>
  );
}

export const PEEK_FORM_CSS = `
.otf-peek { display: flex; flex-direction: column; gap: 4px; }
.otf-peek > .otp { margin-top: 8px; }
.otf-peek form { display: flex; flex-direction: column; gap: 8px; }
.otf-peek label { font: 700 var(--ot-text-xl)/1.1 var(--ot-font-head); }
.otf-peek-row { display: flex; gap: 8px; }
.otf-peek-row input { flex: 1 1 0; min-width: 0; height: 50px; box-sizing: border-box; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 14px; font: inherit; font-size: max(16px, 1em); }
.otf-peek-row input::placeholder { color: var(--ot-faint); }
.otf-peek-row .otf-primary { flex: none; padding: 6px 18px; }
.otf-peek-promise { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otf-peek-sample { align-self: flex-start; min-height: 44px; padding: 0; border: 0; background: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-base); text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
@media (max-width: 359px) { .otf-peek-row { flex-direction: column; } }
`;
