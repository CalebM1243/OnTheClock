/**
 * "See your own league first" on the League page's sign-in card (issue #3217): the front
 * page's box. The front page alone may ask Sleeper (its policy in `api/web.py`), so the name
 * is handed to it after the `#`, the part of an address that is never sent to our server.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { keptName, typedProblem } from "../dashboard/front/peek-name";
import {
  ESPN_TYPED,
  PEEK_BUTTON,
  PEEK_FIELD,
  PEEK_LABEL,
  PEEK_PROMISE,
} from "../dashboard/front/peek-words";
import { isStranger, peekHash, peekHref } from "../dashboard/front/stranger";
import { TYPED_USER_KEY } from "../league/load";
import { browserStore } from "./browser-store";

export function LookFirst(props: { readonly go?: (href: string) => void }): JSX.Element | null {
  const { go = (href: string) => window.location.assign(href) } = props;
  const store = browserStore();
  const [typed, setTyped] = useState(() => store.getItem(TYPED_USER_KEY) || keptName(store));
  const [problem, setProblem] = useState<string | null>(null);
  // Someone the front page would send on to the Draft page can't be shown it there.
  if (!isStranger(store, "", peekHash("someone"))) return null;
  return (
    <form
      class="ots-look"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        const wrong = typedProblem(typed);
        setProblem(wrong);
        if (wrong === null) go(peekHref(typed.trim().replace(/^@/, "")));
      }}
    >
      <label for="ots-look-name">{PEEK_LABEL}</label>
      <div>
        <input
          id="ots-look-name"
          type="text"
          value={typed}
          placeholder={PEEK_FIELD}
          aria-describedby="ots-look-promise"
          autocomplete="off"
          autocapitalize="none"
          autocorrect="off"
          spellcheck={false}
          enterkeyhint="go"
          maxLength={80}
          onInput={(event) => setTyped(event.currentTarget.value)}
        />
        <button type="submit" class="ot-btn">
          {PEEK_BUTTON}
        </button>
      </div>
      {problem !== null && (
        <p role="alert">
          {problem === ESPN_TYPED ? (
            <>
              That's an ESPN league. ESPN keeps leagues private, so it takes{" "}
              <a href="/app/extension/">our Chrome extension</a>.
            </>
          ) : (
            problem
          )}
        </p>
      )}
      <p id="ots-look-promise">{PEEK_PROMISE}</p>
    </form>
  );
}

export const LOOK_CSS = `
.ots-look { order: 2; width: 100%; max-width: 360px; margin: var(--ot-space-4) 0 0; display: flex; flex-direction: column; gap: var(--ot-space-2); }
.ots-look label { font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.ots-look > div { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); }
.ots-look input { flex: 1 1 9rem; min-width: 0; min-height: var(--ot-control); box-sizing: border-box; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 var(--ot-space-3); font: inherit; font-size: max(16px, 1em); }
.ots-look p { align-self: center; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ots-look p[role="alert"] { color: var(--ot-text); }
`;
