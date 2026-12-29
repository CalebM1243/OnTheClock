/**
 * Whose drafts, and which one: the username form and the list of a person's finished
 * Sleeper and ESPN drafts, as the rewind (/app/rewind/) and the best possible draft
 * (/app/hindsight/) both ask.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { RewindDraftOut } from "../core/api.gen";
import { usernameProblem } from "../core/username";
import { Loading } from "../league/Loading";
import { KeyForm } from "../site/KeyForm";
import { Problem } from "../site/Problem";
import { loadChoice } from "../league/choice";
import { isSleeperId } from "../site/sleeper-id";
import {
  heldOn,
  loadDrafts,
  loadEspnDrafts,
  SITE_NAMES,
  validUsername,
  type Failure,
  type LoadedDrafts,
  type RewindFetch,
  type Site,
  type SiteDraft,
} from "./load";

/** The username last looked up, shared by both pages. */
export const USER_KEY = "ontheclock.rewind.user.v1";

/** Whose drafts to open with: the name last looked up here, else the one the League page
 * or a prep page was told, so nobody types it twice. "" for neither. */
export function keptUser(storage: { getItem(key: string): string | null }): string {
  // The last key is where the prep pages keep it (site/league-link.ts, too big to load).
  const kept =
    storage.getItem(USER_KEY) ??
    loadChoice(storage)?.username ??
    storage.getItem("ontheclock.keepers.sleeperUser.v1") ??
    "";
  return validUsername(kept.trim()) ? kept.trim() : "";
}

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

/** ESPN's list has no dates, so a season stands for its September. */
const heldAt = (draft: SiteDraft): number =>
  draft.startedAt ?? Date.UTC(Number(draft.season), 8, 1);

export interface Lists {
  readonly sleeper: LoadedDrafts | null;
  readonly espn: LoadedDrafts | null;
}

const listed = (loaded: LoadedDrafts | null, site: Site): SiteDraft[] =>
  loaded?.kind === "ok" ? loaded.drafts.map((draft) => ({ ...draft, site })) : [];

/** Both sites' drafts, newest first. */
export const bothSites = (lists: Lists): SiteDraft[] =>
  [...listed(lists.sleeper, "sleeper"), ...listed(lists.espn, "espn")].sort(
    (a, b) => heldAt(b) - heldAt(a),
  );

/** The person's drafts on both sites, read once `ready`: ESPN's from what the extension
 * sent, Sleeper's once a username is given. */
export function useDrafts(
  props: { readonly fetch: RewindFetch; readonly serverUrl: string },
  token: string,
  user: string,
  ready: boolean,
  attempt: number,
): Lists {
  const { fetch, serverUrl } = props;
  const [sleeper, setSleeper] = useState<LoadedDrafts | null>(null);
  const [espn, setEspn] = useState<LoadedDrafts | null>(null);
  useEffect(() => {
    if (user === "" || !ready) return undefined;
    let live = true;
    setSleeper(null);
    void loadDrafts(fetch, serverUrl, token, user).then((result) => {
      if (live) setSleeper(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, user, attempt, ready]);
  useEffect(() => {
    if (!ready) return undefined;
    let live = true;
    setEspn(null);
    void loadEspnDrafts(fetch, serverUrl, token).then((result) => {
      if (live) setEspn(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, attempt, ready]);
  return { sleeper: user === "" ? null : sleeper, espn };
}

/** A list that did not load: the key to give, or what went wrong. */
function Refused(props: {
  readonly failed: Failure;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
}): JSX.Element {
  const { failed } = props;
  if (failed.kind === "needs-key")
    return <KeyForm wrongKey={failed.wrongKey} onKey={props.onKey} />;
  return <Problem page what="your drafts" message={failed.message} onRetry={props.onRetry} />;
}

function Held({ draft }: { readonly draft: SiteDraft }): JSX.Element {
  return (
    <span>
      {SITE_NAMES[draft.site]} · {draft.season}
      {draft.startedAt !== null && ` · ${heldOn(draft.startedAt)}`}
      {draft.teams !== null && ` · ${draft.teams} teams`}
      {draft.rounds !== null && `, ${draft.rounds} rounds`}
    </span>
  );
}

function Choice(props: {
  readonly draft: SiteDraft;
  readonly onPick: (draft: SiteDraft) => void;
}): JSX.Element {
  const { draft } = props;
  const key = `${draft.site}-${draft.draftId}`;
  return (
    <li>
      <button
        type="button"
        class="otw-draft"
        disabled={draft.problem !== null}
        aria-describedby={draft.problem === null ? undefined : `otw-why-${key}`}
        onClick={() => props.onPick(draft)}
      >
        <b aria-hidden="true">{`’${draft.season.slice(-2)}`}</b>
        <strong>{draftName(draft)}</strong>
        <Held draft={draft} />
      </button>
      {draft.problem !== null && (
        <p class="otw-why" id={`otw-why-${key}`}>
          {draft.problem}
        </p>
      )}
    </li>
  );
}

export function DraftsBody(props: {
  readonly lists: Lists;
  /** The username looked up, "" before one was given. */
  readonly user: string;
  readonly onKey: (key: string) => void;
  readonly onRetry: () => void;
  readonly onPick: (draft: SiteDraft) => void;
}): JSX.Element | null {
  const { sleeper, espn } = props.lists;
  const asked = props.user !== "";
  if (asked && sleeper === null) return <Loading shape="rows">Looking for your drafts…</Loading>;
  if (sleeper !== null && sleeper.kind !== "ok") {
    return <Refused failed={sleeper} onKey={props.onKey} onRetry={props.onRetry} />;
  }
  // Without a username ESPN's list is all there is, and there may be none to wait for.
  if (espn === null) return asked ? <Loading shape="rows">Looking for your drafts…</Loading> : null;
  if (espn.kind === "needs-key" || (espn.kind === "problem" && !asked)) {
    return <Refused failed={espn} onKey={props.onKey} onRetry={props.onRetry} />;
  }
  const drafts = bothSites(props.lists);
  if (drafts.length === 0) {
    return asked ? (
      <p class="ots-status">No finished 2025 or 2026 Sleeper drafts for that username.</p>
    ) : null;
  }
  return (
    <section class="ots-card" aria-labelledby="otw-drafts-title">
      <h2 id="otw-drafts-title" class="otw-kicker">
        Your drafts
      </h2>
      {espn.kind === "problem" && (
        <p class="ots-status">Your ESPN drafts didn't load. {espn.message}</p>
      )}
      <ul class="otw-drafts">
        {drafts.map((draft) => (
          <Choice key={`${draft.site}-${draft.draftId}`} draft={draft} onPick={props.onPick} />
        ))}
      </ul>
    </section>
  );
}

export function draftName(draft: RewindDraftOut): string {
  if (draft.mock) return "Mock draft";
  return draft.name ?? "League draft";
}
