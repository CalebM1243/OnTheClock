/**
 * Whose drafts, and which one: the username form and the list of a person's finished
 * Sleeper drafts, as the rewind (/app/rewind/) and the best possible draft
 * (/app/hindsight/) both ask.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { RewindDraftOut } from "../core/api.gen";
import { usernameProblem } from "../core/username";
import { Loading } from "../league/Loading";
import { KeyForm } from "../site/KeyForm";
import { Problem } from "../site/Problem";
import { isSleeperId } from "../site/sleeper-id";
import { heldOn, type LoadedDrafts } from "./load";

/** The username last looked up, shared by both pages. */
export const USER_KEY = "ontheclock.rewind.user.v1";

export function UserForm(props: {
  readonly user: string;
  readonly onChoose: (user: string) => void;
}): JSX.Element {
  const [value, setValue] = useState(props.user);
  const [problem, setProblem] = useState("");
  return (
    <form
      class="otl-form otw-form"
      onSubmit={(event) => {
        event.preventDefault();
        const wrong = usernameProblem(value);
        if (wrong !== null) {
          setProblem(wrong.message);
          return;
        }
        setProblem("");
        props.onChoose(value.trim());
      }}
    >
      <label>
        Sleeper username
        <input
          autocomplete="username"
          autocapitalize="off"
          spellcheck={false}
          maxLength={40}
          value={isSleeperId(value) ? "" : value}
          // People write their name as "@name"; Sleeper's names have no "@".
          onInput={(event) =>
            setValue((event.target as HTMLInputElement).value.replace(/^\s*@/, ""))
          }
        />
      </label>
      <button type="submit" class="ot-btn" data-kind="primary">
        Find my drafts
      </button>
      {problem !== "" && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </form>
  );
}

export function DraftsBody(props: {
  readonly loaded: LoadedDrafts | null;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  readonly onPick: (draft: RewindDraftOut) => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading shape="rows">Looking for your drafts…</Loading>;
  if (loaded.kind === "needs-key")
    return <KeyForm wrongKey={loaded.wrongKey} onKey={props.onKey} />;
  if (loaded.kind === "problem")
    return <Problem page what="your drafts" message={loaded.message} onRetry={props.onRetry} />;
  if (loaded.drafts.length === 0) {
    return <p class="ots-status">No finished 2025 or 2026 Sleeper drafts for that username.</p>;
  }
  return (
    <section class="ots-card" aria-labelledby="otw-drafts-title">
      <h2 id="otw-drafts-title" class="otw-kicker">
        Your drafts
      </h2>
      <ul class="otw-drafts">
        {loaded.drafts.map((draft) => (
          <li key={draft.draftId}>
            <button
              type="button"
              class="otw-draft"
              disabled={draft.problem !== null}
              aria-describedby={draft.problem === null ? undefined : `otw-why-${draft.draftId}`}
              onClick={() => props.onPick(draft)}
            >
              <b aria-hidden="true">{`’${draft.season.slice(-2)}`}</b>
              <strong>{draftName(draft)}</strong>
              <span>
                {draft.season} · {heldOn(draft.startedAt)}
                {draft.teams !== null && ` · ${draft.teams} teams`}
                {draft.rounds !== null && `, ${draft.rounds} rounds`}
              </span>
            </button>
            {draft.problem !== null && (
              <p class="otw-why" id={`otw-why-${draft.draftId}`}>
                {draft.problem}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function draftName(draft: RewindDraftOut): string {
  if (draft.mock) return "Mock draft";
  return draft.name ?? "League draft";
}
