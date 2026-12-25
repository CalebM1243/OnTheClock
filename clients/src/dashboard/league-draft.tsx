/**
 * Following a Sleeper league's draft from the Draft page: a league's link or number
 * is turned into the draft it holds, and a league chosen on the League page that has
 * not finished drafting is offered by name above the link box.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { draftIdFromInput } from "../core/sleeper";
import { wasRead, type LeagueProblem, type SleeperLeagueRead } from "../league/draft-state";
import { leagueIdFromInput } from "../league/load";
import {
  otherPlatform,
  SIGN_IN_FIRST_TO_FOLLOW,
  USERNAME_ON_DRAFT_PAGE,
  whatWasPasted,
  type Problem,
} from "../league/pasted";

/** Reads a Sleeper league's state (the server's `format` answer); null: can't be read; a
 * {@link LeagueProblem}: not signed in, the server off or busy. */
export type ReadLeague = (
  leagueId: string,
  token: string,
  /** A Sleeper username: the answer then holds that user's seat in the draft. */
  user?: string,
  /** Called when the read failed (not when there is just nothing to read). */
  onFail?: () => void,
) => Promise<SleeperLeagueRead | LeagueProblem | null>;

export const NOT_A_DRAFT = "That is not a Sleeper draft. Paste the draft's link, or its number.";
export const LEAGUE_UNREAD =
  "Couldn't read that league from Sleeper. Check the link, or paste the draft's link.";
export const NO_DRAFT_YET =
  "That league has no draft set up in Sleeper yet. Set it up there, then come back.";
export const ALREADY_DRAFTED =
  "That league has already drafted. Paste the draft's link to look at that draft.";

export type Resolved =
  { readonly kind: "draft"; readonly draftId: string } | ({ readonly kind: "problem" } & Problem);

/** Why `text` is not a draft: another platform's link, a username, or just not one. */
function notADraft(text: string): Resolved {
  const pasted = whatWasPasted(text);
  const platform = otherPlatform(pasted);
  if (platform !== null) return { kind: "problem", ...platform };
  if (pasted === "username") return { kind: "problem", ...USERNAME_ON_DRAFT_PAGE };
  return { kind: "problem", message: NOT_A_DRAFT };
}

/** The answer when no look at Sleeper is needed: a draft's link, or any input when
 * leagues can't be read; `null` when a league has to be read first. */
export function resolveAtOnce(text: string, read: ReadLeague | undefined): Resolved | null {
  const draftId = draftIdFromInput(text);
  const leagueId = leagueIdFromInput(text);
  const bare = /^\d+$/.test(text.trim());
  if (draftId !== null && (!bare || read === undefined || leagueId === null)) {
    return { kind: "draft", draftId };
  }
  if (leagueId === null || read === undefined) return notADraft(text);
  return null;
}

/** What a person typed or pasted into the draft box: a draft's link or number, or a
 * league's link or number (its current draft is followed). A bare number is tried as a
 * league first and as a draft if Sleeper knows no such league. */
export async function resolveInput(
  text: string,
  token: string,
  read: ReadLeague | undefined,
): Promise<Resolved> {
  const quick = resolveAtOnce(text, read);
  if (quick !== null) return quick;
  const draftId = draftIdFromInput(text);
  const found = await read?.(leagueIdFromInput(text) ?? "", token);
  if (found === null || found === undefined || !wasRead(found)) {
    // A bare number may well be a draft: follow it, as when Sleeper knows no such league.
    if (draftId !== null) return { kind: "draft", draftId };
    // Not "the link is bad" when the person can fix it: the link stays in the box.
    if (found?.problem === "signin") return { kind: "problem", ...SIGN_IN_FIRST_TO_FOLLOW };
    return { kind: "problem", message: found?.message ?? LEAGUE_UNREAD };
  }
  const { state } = found;
  if (state.kind === "drafted" || state.kind === "over") {
    return { kind: "problem", message: ALREADY_DRAFTED };
  }
  return state.draftId === null
    ? { kind: "problem", message: NO_DRAFT_YET }
    : { kind: "draft", draftId: state.draftId };
}

/** A read that failed: says so, and reloads the page to ask again. */
export function Unread(): JSX.Element {
  return (
    <p role="alert">
      We couldn&apos;t load your draft.{" "}
      <button type="button" class="ot-btn" data-kind="quiet" onClick={() => location.reload()}>
        Try again
      </button>
    </p>
  );
}

/** The league chosen on the League page, when it hasn't finished drafting: one button to
 * follow its draft. Nothing is shown while it is read; a read that failed says so (#1548). */
export function FollowLeague(props: {
  readonly leagueId: string | null;
  readonly token: string;
  readonly ready: boolean;
  readonly read: ReadLeague | undefined;
  readonly onFollow: (draftId: string) => void;
}): JSX.Element | null {
  const { leagueId, token, ready, read } = props;
  const [found, setFound] = useState<{ draftId: string; name: string | null } | false | null>(null);
  useEffect(() => {
    setFound(null);
    if (leagueId === null || read === undefined || !ready) return undefined;
    let live = true;
    const unread = (): void => {
      if (live) setFound(false);
    };
    void read(leagueId, token, undefined, unread).then((got) => {
      const state = wasRead(got) ? got.state : undefined;
      if (!live || state === undefined || state.kind === "drafted" || state.kind === "over") return;
      if (state.draftId !== null && wasRead(got)) {
        setFound({ draftId: state.draftId, name: got.name });
      }
    });
    return () => {
      live = false;
    };
  }, [leagueId, token, ready, read]);
  if (found === false) return <Unread />;
  if (found === null) return null;
  return (
    <button type="button" class="otd-follow-league" onClick={() => props.onFollow(found.draftId)}>
      Follow {found.name ?? "your league"}'s draft
    </button>
  );
}

/** Follow what was typed: at once when no league has to be read, else after reading it.
 * Says what went wrong through `onProblem`, and that it is reading through `onReading`. */
export function submitDraft(
  text: string,
  token: string,
  read: ReadLeague | undefined,
  to: {
    readonly onGo: (draftId: string) => void;
    readonly onProblem: (problem: Problem | null) => void;
    readonly onReading: (reading: boolean) => void;
  },
): void {
  const arrived = (found: Resolved): void => {
    if (found.kind === "draft") to.onGo(found.draftId);
    else
      to.onProblem({
        message: found.message,
        ...(found.link === undefined ? {} : { link: found.link }),
      });
  };
  const now = resolveAtOnce(text, read);
  if (now !== null) {
    arrived(now);
    return;
  }
  to.onReading(true);
  to.onProblem(null);
  void resolveInput(text, token, read).then((found) => {
    to.onReading(false);
    arrived(found);
  });
}

/** The box for a draft's link or number (a league's works too). */
export function DraftBox(props: {
  readonly value: string;
  readonly onInput: (value: string) => void;
}): JSX.Element {
  return (
    <>
      <label>
        Draft link or number
        <input
          name="draft"
          value={props.value}
          onInput={(event) => props.onInput(event.currentTarget.value)}
          placeholder="https://sleeper.com/draft/nfl/…"
          inputMode="url"
          autocomplete="off"
          autocapitalize="off"
          spellcheck={false}
        />
      </label>
      <small>A league's link or number works too: its draft is followed.</small>
    </>
  );
}
