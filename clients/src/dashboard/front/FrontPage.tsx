/**
 * The front page: what a stranger sees at /app/ with nothing saved. What the app does in
 * one sentence, a picture of it, whether it works with their league, and how to start.
 * It makes no claim about winning: the only result it may name is in the results wording.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import {
  googleStartHref,
  probeAccount,
  type AccountProbe,
  type Signup,
} from "../../site/account-probe";

/** The words that change with who may sign up. */
export function signInWords(signup: Signup): { readonly button: string; readonly note: string } {
  if (signup === "open") {
    return { button: "Sign in with Google", note: "Free. No invite needed." };
  }
  if (signup === "full") {
    return {
      button: "Sign in with Google (full for new people)",
      note: "Handcuff is full for new people right now. If you already have an account, sign in.",
    };
  }
  return {
    button: "Sign in with Google (invite only)",
    note: "Invite only for now. Use the Google account you were invited with.",
  };
}

/** A phone: a touch screen, where an ESPN league needs the extension on a computer first. */
export function onPhone(): boolean {
  return typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches;
}

/** The approved mark: an H of two posts joined by a football. Its colours are the page's
 * tokens (the starter in the accent, the backup in the text colour), so it follows the look. */
export function Mark(props: { readonly size: number }): JSX.Element {
  return (
    <svg
      class="otf-mark"
      viewBox="12 12 72 72"
      width={props.size}
      height={props.size}
      aria-hidden="true"
      focusable="false"
    >
      <mask id="otf-mask-posts" maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96">
        <rect width="96" height="96" fill="white" />
        <path d="M24 48Q48 21 72 48Q48 75 24 48Z" fill="black" />
      </mask>
      <g mask="url(#otf-mask-posts)">
        <rect x="17" y="16" width="17" height="64" rx="8.5" fill="var(--ot-accent)" />
        <rect x="62" y="16" width="17" height="64" rx="8.5" fill="var(--ot-text)" />
      </g>
      <mask id="otf-mask-ball" maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96">
        <path d="M29.5 48Q48 26 66.5 48Q48 70 29.5 48Z" fill="white" />
        <path
          d="M41 48H55M44 44v8M52 44v8"
          stroke="black"
          stroke-width="2.6"
          stroke-linecap="round"
        />
      </mask>
      <rect
        x="24"
        y="30"
        width="48"
        height="36"
        fill="var(--ot-accent)"
        mask="url(#otf-mask-ball)"
      />
    </svg>
  );
}

/** The results the page shows, in the owner's words (12-24; wording rules in docs/CLAIMS.md).
 * Replays of past seasons, not what users got; the page says so beside the numbers and the
 * full method is on the Stats page, which the link leads to. */
export const RESULT = {
  title: "More trips to the playoffs",
  with: { value: "63%", label: "with Handcuff's picks" },
  without: { value: "53%", label: "with the manager's own" },
  qualifier: "In replays of 1,200 real drafts, before any trades or pickups.",
  lineup: "About 0.9 more points a week from your lineup.",
  lineupNote: "On past Sleeper leagues, checking before every kickoff.",
  how: { label: "How we tested", href: "stats/#how-we-tested" },
} as const;

/** What the app covers, in the order of a season. Drafts first: they are the specialty. */
export const COVERS: readonly { readonly title: string; readonly text: string }[] = [
  {
    title: "Live drafts",
    text: "Who to take now, and who will probably still be there at your next pick. Snake and auction, redraft and dynasty. This is our specialty.",
  },
  {
    title: "Before the draft",
    text: "Practice drafts against computer teams, a board of player tiers for your scoring, a keeper calculator and a cheat sheet to print.",
  },
  {
    title: "Lineups, every week",
    text: "Your odds for the week, any starter who is out or on a bye, the swaps worth making, and a phone alert before kickoff only when something needs a change.",
  },
  {
    title: "Waivers and trades",
    text: "Free agents worth adding and a check on a trade offer. They are suggestions, and you make every move yourself.",
  },
  {
    title: "The whole season",
    text: "Playoff odds, power rankings and rivalries for your league.",
  },
];

function KeyBox(props: {
  readonly open: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <details class="otf-key" open={props.open ? true : undefined}>
      <summary>I have an access key</summary>
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          const key = value.trim();
          if (key === "") setProblem("Paste your access key first.");
          else if (key.length > 512) setProblem("That key is too long to be right.");
          else props.onKey(key);
        }}
      >
        <label>
          Access key
          <input
            name="token"
            type="password"
            value={value}
            autocomplete="off"
            spellcheck={false}
            maxLength={600}
            onInput={(event) => setValue(event.currentTarget.value)}
          />
          <small>A key you were given. It stays on this device.</small>
        </label>
        {problem === null ? null : (
          <p class="otf-problem" role="alert">
            {problem}
          </p>
        )}
        <button type="submit" class="otf-secondary">
          Use this key
        </button>
      </form>
    </details>
  );
}

/** The results block: the playoff numbers big, the replay qualifier, and the way to the method. */
function Result(): JSX.Element {
  return (
    <section class="otf-result" aria-label="Results from past seasons">
      <p class="otf-result-title">{RESULT.title}</p>
      <div class="otf-result-numbers">
        <p>
          <strong class="otf-big otf-big-yes">{RESULT.with.value}</strong>
          <span>{RESULT.with.label}</span>
        </p>
        <p>
          <strong class="otf-big">{RESULT.without.value}</strong>
          <span>{RESULT.without.label}</span>
        </p>
      </div>
      <p class="otf-result-print">
        {RESULT.qualifier} <a href={RESULT.how.href}>{RESULT.how.label}</a>
      </p>
      <p class="otf-result-lineup">
        {RESULT.lineup} <span>{RESULT.lineupNote}</span>
      </p>
    </section>
  );
}

/** What the app covers, and what it does not cover yet. */
function Covers(): JSX.Element {
  return (
    <section class="otf-covers" aria-labelledby="otf-covers-h">
      <h2 id="otf-covers-h">An all-round helper: what it covers</h2>
      <ul>
        {COVERS.map((item) => (
          <li key={item.title}>
            <strong>{item.title}</strong> {item.text}
          </li>
        ))}
      </ul>
      <p class="otf-limits">
        Not covered yet: Yahoo leagues, and defensive players (IDP), which it doesn't rate.
      </p>
    </section>
  );
}

export function FrontPage(props: {
  /** What the server said about sign-in (null: not yet, or it can't say). */
  readonly account: AccountProbe | null;
  readonly phone: boolean;
  /** The picture of the panel. */
  readonly picture: string;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const { account } = props;
  const googleOffered = account === null || account.google;
  const words = signInWords(account?.signup ?? "invite");
  return (
    <div class="otf">
      <p class="otf-brand">
        <Mark size={36} /> Handcuff
      </p>
      <h1>Built to help you win your league.</h1>
      <p class="otf-lede">
        Live draft help is the specialty. Then your lineup, waivers and trades, all season.
      </p>
      <p class="otf-works">Works with Sleeper and ESPN</p>
      {googleOffered ? (
        <>
          <a class="otf-primary" href={googleStartHref("/app/")}>
            {words.button}
          </a>
          <p class="otf-note">{words.note}</p>
        </>
      ) : (
        <p class="otf-note">Sign in with Google isn't offered here. Use an access key.</p>
      )}
      <img
        class="otf-picture"
        src={props.picture}
        width={390}
        height={520}
        alt="The Handcuff panel in a draft: the top pick for your team with its reasons, and the other options with each one's chance of still being there at your next pick."
      />
      <Result />
      <div class="otf-actions">
        <a class="otf-secondary" href="extension/">
          Get the Chrome extension
        </a>
        <a
          class="otf-secondary"
          href={googleOffered ? googleStartHref("/app/practice/") : "practice/"}
        >
          Try a practice draft
          <small>{googleOffered ? "after you sign in" : "with your key"}</small>
        </a>
      </div>
      <Covers />
      {props.phone ? (
        <p class="otf-phone">
          On a phone: a Sleeper draft works right here. An ESPN league needs the Chrome extension on
          a computer once, and your phone can follow along after that.
        </p>
      ) : null}
      <KeyBox open={!googleOffered} onKey={props.onKey} />
      <ul class="otf-facts">
        <li>It only reads your league. It never picks for you.</li>
        <li>It is free.</li>
        <li>It isn't made by Sleeper, ESPN or the NFL.</li>
      </ul>
      <nav class="otf-links" aria-label="More about Handcuff">
        <a href="guide/">Guide</a>
        <a href="privacy/">Privacy</a>
        <a href="terms/">Terms</a>
        <a href="privacy/#contact">Contact</a>
      </nav>
    </div>
  );
}

/** The front page with the server's answer: a signed-in person is sent on to the draft page. */
export function Front(props: {
  readonly picture: string;
  readonly phone?: boolean;
  readonly probe?: () => Promise<AccountProbe | null>;
  readonly onSignedIn: () => void;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [account, setAccount] = useState<AccountProbe | null>(null);
  const ask = props.probe ?? probeAccount;
  const { onSignedIn } = props;
  useEffect(() => {
    let live = true;
    void ask().then((found) => {
      if (!live) return;
      setAccount(found);
      if (found?.signedIn === true) onSignedIn();
    });
    return () => {
      live = false;
    };
  }, [ask, onSignedIn]);
  return (
    <FrontPage
      account={account}
      phone={props.phone ?? onPhone()}
      picture={props.picture}
      onKey={props.onKey}
    />
  );
}

export const FRONT_CSS = `
.otf { width: 100%; max-width: 440px; margin: 0 auto; padding: 20px 22px 40px; box-sizing: border-box; display: flex; flex-direction: column; gap: 14px; }
.otf p, .otf ul { margin: 0; }
.otf-brand { display: flex; align-items: center; gap: 10px; font-weight: 800; font-size: 20px; color: var(--ot-accent); letter-spacing: -0.01em; }
.otf-mark { flex: none; }
.otf-result { border: 1px solid var(--ot-line); border-radius: 14px; background: var(--ot-surface); padding: 14px 16px; display: flex; flex-direction: column; gap: 8px; }
.otf-result-title { color: var(--ot-text-2); font-size: 15px; font-weight: 700; }
.otf-result-numbers { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.otf-result-numbers p { display: flex; flex-direction: column; gap: 2px; }
.otf-result-numbers span { color: var(--ot-muted); font-size: 14px; }
.otf-big { font-size: 52px; line-height: 1; font-weight: 800; letter-spacing: -0.03em; color: var(--ot-muted); }
.otf-big-yes { color: var(--ot-accent); }
.otf-result-lineup span { color: var(--ot-muted); }
.otf-result-lineup { color: var(--ot-text-2); font-size: 14px; border-top: 1px solid var(--ot-line); padding-top: 10px; }
.otf-result-print { color: var(--ot-muted); font-size: 14px; }
.otf-covers h2 { margin: 6px 0 8px; font-size: 18px; }
.otf-covers ul { padding: 0; list-style: none; display: flex; flex-direction: column; gap: 12px; color: var(--ot-text-2); font-size: 15px; }
.otf-covers strong { color: var(--ot-text); display: block; font-size: 16px; }
.otf-limits { margin-top: 12px !important; color: var(--ot-muted); font-size: 14px; }
.otf h1 { margin: 0; font-size: 30px; line-height: 1.15; letter-spacing: -0.02em; }
.otf-lede { color: var(--ot-text-2); font-size: 17px; }
.otf-works { color: var(--ot-muted); font-size: 14px; font-weight: 600; }
.otf-primary, .otf-secondary { display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 50px; border-radius: 12px; font: inherit; font-weight: 700; text-decoration: none; text-align: center; box-sizing: border-box; padding: 6px 14px; cursor: pointer; }
.otf-primary { background: var(--ot-accent); color: var(--ot-accent-ink); border: 0; }
.otf-secondary { background: var(--ot-surface); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
.otf-secondary small { font-weight: 400; color: var(--ot-muted); }
.otf-note { color: var(--ot-muted); font-size: 14px; }
.otf-picture { width: 100%; height: auto; max-width: 390px; align-self: center; border-radius: 16px; border: 1px solid var(--ot-line); background: var(--ot-surface); margin-top: 6px; }
.otf-actions { display: flex; flex-direction: column; gap: 10px; }
.otf-phone { color: var(--ot-text-2); font-size: 15px; border-left: 3px solid var(--ot-accent); padding-left: 12px; }
.otf-key summary { cursor: pointer; color: var(--ot-text-2); min-height: 44px; display: flex; align-items: center; }
.otf-key form { display: flex; flex-direction: column; gap: 12px; padding: 4px 0 8px; }
.otf-key label { display: flex; flex-direction: column; gap: 6px; font-weight: 600; font-size: 14px; }
.otf-key small { font-weight: 400; color: var(--ot-muted); }
.otf-key input { height: 48px; border-radius: 12px; border: 1px solid var(--ot-line-strong); background: var(--ot-inset); color: var(--ot-text); padding: 0 14px; font: inherit; }
.otf-problem { color: var(--ot-bad); font-size: 14px; }
.otf-facts { padding: 0; list-style: none; display: flex; flex-direction: column; gap: 4px; color: var(--ot-muted); font-size: 14px; border-top: 1px solid var(--ot-line); padding-top: 14px; }
.otf-links { display: flex; flex-wrap: wrap; gap: 4px 6px; }
.otf-links a { display: inline-flex; align-items: center; min-height: 44px; padding: 0 10px 0 0; font-size: 15px; }
@media (min-width: 900px) {
  .otf { max-width: 960px; display: grid; grid-template-columns: 1fr 390px; column-gap: 56px; row-gap: 14px; align-content: start; padding-top: 64px; }
  .otf > * { grid-column: 1; }
  .otf > .otf-picture { grid-column: 2; grid-row: 1 / span 7; margin-top: 0; }
}
`;
