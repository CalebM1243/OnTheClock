/** The one screen a page shows someone who isn't signed in (#1304): its title, then one
 * card that says what signing in gets them, with the sign-in button (or the access key
 * field where the server has no Google sign-in). Nothing else of the page is drawn. */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { SiteFooter } from "../ui/SiteNav";
import { useProbeState } from "./account-probe";
import { KeyForm } from "./KeyForm";
import { PageHeader, saidAbove } from "./PageHeader";
import { PageTitle } from "./PageTitle";
import { wasSignedIn } from "./signed-in-note";
import { Skeleton } from "./Skeleton";

/** Whether to draw `SignInPage` in place of the page: the server asked for a key, Google
 * sign-in is offered and this browser has neither a session nor a key, or (with no key)
 * the server hasn't said yet, so that the page never shows and then vanishes. A browser
 * that was signed in last time, or has the person's league (`known`), doesn't wait for
 * that answer: on a weak signal it takes seconds, and it is nearly always still signed in. */
export function useSignedOut(token: string, asked: boolean, known = false): boolean {
  const probe = useProbeState();
  if (asked) return true;
  if (token !== "") return false;
  if (probe === undefined) return !known && !signedInBefore();
  return probe?.google === true && !probe.signedIn;
}

function signedInBefore(): boolean {
  try {
    return wasSignedIn(window.localStorage);
  } catch {
    return false; // blocked storage
  }
}

/** Drawn where a part of a page learns the server wants a key: tells the page, which then
 * draws the gate in place of everything. */
export function Locked(props: {
  readonly wrongKey: boolean;
  readonly onLock: (wrongKey: boolean) => void;
}): null {
  useEffect(() => props.onLock(props.wrongKey), [props.wrongKey]);
  return null;
}

const WORDS = {
  league: ["League", "Sign in to see your league", "Works with Sleeper and ESPN leagues."],
  board: ["Board", "Sign in to see your tiers", "Every player ranked for your league's scoring."],
  scouting: ["Scouting", "Sign in to scout your league", "How each manager in your league drafts."],
  rewind: [
    "Past draft",
    "Sign in to replay a draft",
    "See how your draft would have gone with Handcuff.",
  ],
  dynasty: ["Dynasty values", "Sign in to see dynasty values", ""],
  stats: [
    "How it did",
    "Sign in to see how it did",
    "What the advice would have done in past drafts.",
  ],
  strategies: [
    "Draft strategies",
    "Sign in to see which strategies work",
    "Well-known plans, tested against the advice.",
  ],
  account: [
    "Account",
    "Sign in to see your account",
    "What Handcuff keeps about you, and how to delete it.",
  ],
} as const;

export type GatedPage = keyof typeof WORDS;

/** The title over the sign-in card. */
export const gateTitle = (page: GatedPage): string => WORDS[page][0];

/** A closed door with its handle: ours, drawn in the text color. */
function Door(): JSX.Element {
  return (
    <svg class="ots-gate-art" viewBox="0 0 64 64" aria-hidden="true" focusable="false">
      <path d="M14 56V10a2 2 0 0 1 2-2h32a2 2 0 0 1 2 2v46" />
      <path d="M6 56h52" />
      <circle class="ots-gate-knob" cx="41" cy="33" r="3" />
    </svg>
  );
}

export function SignInPage(props: {
  readonly page: GatedPage;
  readonly wrongKey: boolean;
  readonly onKey: (key: string) => void;
  /** The footer's current link, where the page is in the footer. */
  readonly current?: string;
  /** What just happened, said above the card ("You're signed out."). */
  readonly note?: string;
}): JSX.Element {
  const [title, heading, sentence] = WORDS[props.page];
  const probe = useProbeState();
  const signup = probe?.signup;
  return (
    <div class="ots-frame">
      <PageHeader page={props.page} heading={null} />
      <PageTitle said={saidAbove(props.page, title)}>{title}</PageTitle>
      {props.note !== undefined && (
        <p class="ots-status" role="status">
          {props.note}
        </p>
      )}
      {probe === undefined ? (
        <>
          <p class="ot-sr" role="status">
            Loading…
          </p>
          <Skeleton shape="card" />
        </>
      ) : (
        <section class="ots-card ots-gate" aria-labelledby="ots-gate-title">
          <Door />
          <h2 id="ots-gate-title">{heading}</h2>
          {sentence !== "" && <p>{sentence}</p>}
          {signup !== undefined && signup !== "open" && <p>Handcuff is invite only for now.</p>}
          <KeyForm bare wrongKey={props.wrongKey} onKey={props.onKey} />
        </section>
      )}
      <SiteFooter {...(props.current === undefined ? {} : { current: props.current })} />
    </div>
  );
}
