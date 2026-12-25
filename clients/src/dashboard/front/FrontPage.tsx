/**
 * The front page: what a stranger sees at /app/ with nothing saved. What the app does in
 * one sentence, a picture of it, whether it works with their league, and how to start.
 * It makes no claim about winning: the only result it may name is in the results wording.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { googleStartHref, probeAccount, type AccountProbe } from "../../site/account-probe";
import { openedInApp } from "../../site/in-app";
import { BrowserFirst } from "../../ui/BrowserFirst";
import { Clip } from "./Clip";
import { signInWords } from "./sign-in-words";

export { signInWords };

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
        <rect class="otf-post-a" x="17" y="16" width="17" height="64" rx="8.5" />
        <rect class="otf-post-b" x="62" y="16" width="17" height="64" rx="8.5" />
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
      <rect class="otf-post-a" x="24" y="30" width="48" height="36" mask="url(#otf-mask-ball)" />
    </svg>
  );
}

/** The page's first words. The build also puts these, the results and the cards in plain HTML
 * for visitors without scripts (scripts/search-head-plugin.mjs). */
export const HEADLINE = "Built to help you win your league.";
export const LEDE =
  "Live draft help is the specialty. Then your lineup, waivers and trades, all season.";
export const WORKS_WITH = "Works with Sleeper and ESPN";
/** Kept by no ad code and no payment anywhere, and by the Privacy and Terms pages
 * (docs/CLAIMS.md, "Three promises on the front page"). */
export const FREE = "Free. No ads, no betting offers, no card.";
export const LIMITS =
  "Not covered yet: Yahoo leagues, and defensive players (IDP), which it doesn't rate.";

/** The results the page shows, in the owner's words (12-24; wording rules in docs/CLAIMS.md).
 * Replays of past seasons, not what users got; the page says so beside the numbers and the
 * full method is on the Stats page, which the link leads to. */
export const RESULT = {
  championships: {
    value: "69%",
    label: "more championships",
    rates: "Won the title 14.3% of the time, vs 8.5%",
  },
  playoffs: {
    title: "More trips to the playoffs",
    ours: { value: "63%", label: "with Handcuff's picks" },
    without: { value: "53%", label: "with the manager's own" },
  },
  qualifier: "In replays of 1,200 real drafts, before any trades or pickups.",
  how: { label: "How we tested", href: "stats/#how-we-tested" },
} as const;

/** A number shown on a feature card, with its small print (docs/CLAIMS.md wording). */
export const LINEUP_NUMBER = {
  line: "About 3 more points a week than managers' own lineups.",
  note: "On past Sleeper leagues, checking before every kickoff.",
} as const;

export type IconName = "clock" | "board" | "lineup" | "swap" | "chart" | "blade";

const ICON_PATHS: Record<IconName, string> = {
  clock: "M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z",
  board: "M5 4h14v16H5zM9 9h6M9 13h6M9 17h3",
  lineup: "M4 6h3l1.5 2L11 5M4 13h3l1.5 2L11 12M14 7h6M14 14h6",
  swap: "M5 8h13l-3-3M19 16H6l3 3",
  blade: "M6 3h12M12 3v9M8 12h8l-4 8z",
  chart: "M4 20V10M10 20V4M16 20v-7M22 20H2",
};

/** A small line drawing for a card, in the accent colour. Decoration only. */
function Icon(props: { readonly name: IconName }): JSX.Element {
  return (
    <svg
      class="otf-icon"
      viewBox="0 0 24 24"
      width="28"
      height="28"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d={ICON_PATHS[props.name]} />
    </svg>
  );
}

/** The three things shown with a picture of the app's own page (made by scripts/front-images.mjs
 * from the League pages, in the dark look and the light one), under the first screen. */
export const SHOWS: readonly {
  readonly id: "week" | "lineup" | "chances";
  readonly title: string;
  readonly text: string;
  readonly alt: string;
  readonly height: number;
  readonly number?: { readonly line: string; readonly note: string };
}[] = [
  {
    id: "week",
    title: "Your week at a glance",
    text: "Your chance to win this week, and the changes worth making.",
    alt: "The week card: both teams' projected points, your chance to win this week, and the chance once you make the suggested lineup changes.",
    height: 236,
  },
  {
    id: "lineup",
    title: "Your lineup, player by player",
    text: "Any starter who is out or on a bye, and the swaps worth making. A phone alert before kickoff, only when something needs a change. One switch covers up to ten leagues.",
    alt: "The lineup page: five slots, each with the player, the range of points he usually scores and his projection.",
    height: 351,
    number: LINEUP_NUMBER,
  },
  {
    id: "chances",
    title: "Will you make the playoffs?",
    text: "Your odds after every week, in Sleeper leagues.",
    alt: "The playoff chances card: your team's chance of making the playoffs after week 14, how it moved since last week, and a bar for the twelve teams.",
    height: 218,
  },
];

/** What else the app covers, one line each, in the order of a season. Drafts come first:
 * they are the specialty. */
export const COVERS: readonly {
  readonly icon: IconName;
  readonly title: string;
  readonly text: string;
}[] = [
  {
    icon: "clock",
    title: "Live drafts",
    text: "Who to take now, and who will probably still be there at your next pick. Snake and auction drafts, with superflex, tight end premium and unusual scoring. If the connection drops, it reconnects by itself.",
  },
  {
    icon: "board",
    title: "Before the draft",
    text: "Practice drafts against computer teams, a board of player tiers, a keeper calculator and a cheat sheet to print.",
  },
  {
    icon: "swap",
    title: "Waivers and trades",
    text: "Free agents worth adding and a check on a trade offer. They are suggestions, and you make every move yourself.",
  },
  {
    icon: "blade",
    title: "Guillotine leagues",
    text: "Your chance of surviving the week, on Sleeper and ESPN. Bid advice only in ESPN leagues that bid with waiver money (FAAB).",
  },
  {
    icon: "chart",
    title: "The whole season",
    text: "Power rankings and rivalries for your league, and playoff odds (Sleeper leagues).",
  },
];

function KeyBox(props: {
  readonly open: boolean;
  readonly onKey: (key: string) => void;
}): JSX.Element {
  const [value, setValue] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <details class="otf-key" id="access-key" open={props.open ? true : undefined}>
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
  const { championships, playoffs } = RESULT;
  return (
    <section class="otf-result" aria-label="Results from past seasons">
      <p class="otf-result-lead">
        <strong class="otf-huge">{championships.value}</strong>
        <span>
          <b>{championships.label}</b>
          <small>{championships.rates}</small>
        </span>
      </p>
      <div class="otf-result-playoffs">
        <p class="otf-result-title">{playoffs.title}</p>
        <div class="otf-result-numbers">
          <p>
            <strong class="otf-big otf-big-yes">{playoffs.ours.value}</strong>
            <span>{playoffs.ours.label}</span>
          </p>
          <p>
            <strong class="otf-big">{playoffs.without.value}</strong>
            <span>{playoffs.without.label}</span>
          </p>
        </div>
      </div>
      <p class="otf-result-print">
        {RESULT.qualifier} <a href={RESULT.how.href}>{RESULT.how.label}</a>
      </p>
    </section>
  );
}

/** A picture of the app's own page, in the look the visitor's device is in. Both are in the
 * page, and the style rules show one; the one that is hidden is never fetched. */
function Shot(props: {
  readonly id: string;
  readonly alt: string;
  readonly height: number;
}): JSX.Element {
  return (
    <>
      <img
        class="otf-shot-dark"
        src={`front-${props.id}-dark.jpg`}
        width={366}
        height={props.height}
        loading="lazy"
        decoding="async"
        alt={props.alt}
      />
      <img
        class="otf-shot-light"
        src={`front-${props.id}-light.jpg`}
        width={366}
        height={props.height}
        loading="lazy"
        decoding="async"
        alt={props.alt}
      />
    </>
  );
}

/** What the app covers: three things shown, then the rest in a list, and what it does not
 * cover yet. */
function Covers(): JSX.Element {
  return (
    <section class="otf-covers" aria-labelledby="otf-covers-h">
      <h2 id="otf-covers-h">Help all season, not just on draft night</h2>
      <ul class="otf-shows">
        {SHOWS.map((item) => (
          <li key={item.id} class="otf-show">
            <div class="otf-show-text">
              <h3>{item.title}</h3>
              <p>{item.text}</p>
              {item.number === undefined ? null : (
                <p class="otf-card-number">
                  {item.number.line} <small>{item.number.note}</small>
                </p>
              )}
            </div>
            <div class="otf-show-picture">
              <Shot id={item.id} alt={item.alt} height={item.height} />
            </div>
          </li>
        ))}
      </ul>
      <ul class="otf-more">
        {COVERS.map((item) => (
          <li key={item.title}>
            <Icon name={item.icon} />
            <strong>{item.title}</strong> <span>{item.text}</span>
          </li>
        ))}
      </ul>
      <p class="otf-limits">{LIMITS}</p>
    </section>
  );
}

/** Opens the access key box, brings it into view and puts the cursor in its field. */
export function jumpToKeyBox(event: Event): void {
  event.preventDefault();
  const box = document.getElementById("access-key");
  if (box === null) return;
  (box as HTMLDetailsElement).open = true;
  box.scrollIntoView({ block: "center" });
  box.querySelector("input")?.focus({ preventScroll: true });
}

/** The sign-in button and what goes with it (or the key hint on a server without Google). */
function SignIn(props: {
  readonly googleOffered: boolean;
  readonly words: ReturnType<typeof signInWords>;
  /** At the top of the page: says what it costs and what it never shows. */
  readonly free?: boolean;
  /** Someone signed out may try a draft: that comes first, sign-in second. */
  readonly tryDraft?: boolean;
}): JSX.Element {
  const first = props.tryDraft && (
    <a class="otf-primary" href="try/">
      Try a draft now
      <small>No account, about a minute</small>
    </a>
  );
  if (!props.googleOffered) {
    return (
      <>
        {props.free === true ? <p class="otf-free">{FREE}</p> : null}
        {first}
        <p class="otf-note">
          Handcuff is invite only for now.{" "}
          <a href="#access-key" onClick={jumpToKeyBox}>
            Use an access key
          </a>
          .
        </p>
      </>
    );
  }
  // Back to League, not Draft: in season people come for their lineup, and before a
  // draft that page leads to it.
  const signIn = googleStartHref("/app/league/");
  return (
    <>
      {first}
      <BrowserFirst href={signIn}>
        <a class={props.tryDraft ? "otf-secondary" : "otf-primary"} href={signIn}>
          {props.words.button}
        </a>
      </BrowserFirst>
      {props.free === true ? (
        <p class="otf-free">
          {FREE}
          <small> {props.words.underFree}</small>
        </p>
      ) : (
        <p class="otf-note">{props.words.note}</p>
      )}
    </>
  );
}

/** The site's menu, as on every other page: the menu's "Draft" leads here when nothing is saved,
 * so the way on has to be at the top. Its links are repeated here (a test compares them with
 * ui/SiteNav.tsx): sharing that module would add to the download of every other page. */
export const MENU: readonly (readonly [href: string, label: string])[] = [
  ["/app/league/", "League"],
  ["/app/", "Draft"],
  ["/app/board/", "Prep"],
  ["/app/stats/", "Results"],
  ["/app/guide/", "Guide"],
  ["/app/account/", "Account"],
];

function Menu(): JSX.Element {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return undefined;
    // As on the other pages: Escape closes the list and puts focus back on the button.
    const onKey = (event: KeyboardEvent): void => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  return (
    <header class="otf-top">
      <p class="otf-brand">
        <Mark size={36} /> Handcuff
      </p>
      <nav class="otf-menu" aria-label="Handcuff pages">
        <button
          type="button"
          aria-expanded={open}
          aria-controls="otf-menu-list"
          ref={button}
          onClick={() => setOpen(!open)}
        >
          Menu
        </button>
        <div id="otf-menu-list" class={open ? "is-open" : undefined}>
          {MENU.map(([href, label]) => (
            <a key={href} href={href} aria-current={href === "/app/" ? "page" : undefined}>
              {label}
            </a>
          ))}
        </div>
      </nav>
    </header>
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
  const words = signInWords(account === null ? null : account.signup);
  const tryDraft = account?.tryDraft === true;
  return (
    <div class="otf">
      <Menu />
      <div class="otf-intro">
        <h1>{HEADLINE}</h1>
        <p class="otf-lede">{LEDE}</p>
        <p class="otf-works">{WORKS_WITH}</p>
        <SignIn googleOffered={googleOffered} words={words} tryDraft={tryDraft} free />
      </div>
      <Clip
        still={props.picture}
        clip="front-draft.mp4"
        alt="The Handcuff panel in a draft: the top pick for your team with its reasons, and the other options with each one's chance of still being there at your next pick."
      />
      {account?.frontResults === true ? <Result /> : null}
      <div class="otf-actions">
        {props.phone ? null : (
          <a class="otf-secondary otf-chrome" href="extension/">
            Get the Chrome extension
          </a>
        )}
        <a
          class="otf-secondary"
          href={
            // Inside another app Google's page is a dead end: Practice says so itself.
            googleOffered && !openedInApp() ? googleStartHref("/app/practice/") : "practice/"
          }
        >
          {tryDraft ? "Practice a full draft" : "Try a practice draft"}
          <small>{googleOffered ? "after you sign in" : "with your key"}</small>
        </a>
      </div>
      <Covers />
      {props.phone ? (
        <p class="otf-phone">
          On a phone: a Sleeper draft works right here. An ESPN league needs the{" "}
          <a href="extension/">Chrome extension</a> on a computer once, and your phone can follow
          along after that.
        </p>
      ) : null}
      <div class="otf-again">
        <SignIn googleOffered={googleOffered} words={words} tryDraft={tryDraft} />
        <KeyBox open={!googleOffered} onKey={props.onKey} />
      </div>
      <div class="otf-foot">
        <ul class="otf-facts">
          <li>It only reads your league. It never picks for you.</li>
          <li>It isn't made by Sleeper, ESPN or the NFL.</li>
        </ul>
        <nav class="otf-links" aria-label="More about Handcuff">
          <a href="guide/">Guide</a>
          <a href="privacy/">Privacy</a>
          <a href="terms/">Terms</a>
          <a href="privacy/#contact">Contact</a>
          <a href="problem/?from=front">Report a problem</a>
        </nav>
      </div>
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
.otf-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 2px 12px; }
.otf-menu { display: contents; }
.otf-menu button { min-width: 44px; min-height: 44px; padding: 0 14px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-surface); color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; }
.otf-menu div { display: none; flex-basis: 100%; flex-direction: column; }
.otf-menu div.is-open { display: flex; }
.otf-menu a { display: flex; align-items: center; min-height: 44px; padding: 0 12px; border-radius: var(--ot-radius-md); color: var(--ot-text-2); text-decoration: none; font-weight: 500; }
.otf-menu a[aria-current="page"] { color: var(--ot-text); background: var(--ot-raised); font-weight: 650; box-shadow: inset 0 -2px 0 var(--ot-accent-mark); }
@media (forced-colors: active) { .otf-menu a[aria-current="page"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
@media (min-width: 721px) { .otf-menu { display: block; } .otf-menu button { display: none; } .otf-menu div { display: flex; flex-direction: row; gap: 2px; } }
.otf-intro { display: flex; flex-direction: column; gap: 14px; order: 1; }
.otf-shot { order: 2; } .otf-result { order: 3; } .otf-actions { order: 4; } .otf-covers { order: 5; } .otf-phone { order: 6; } .otf-again { order: 7; } .otf-foot { order: 8; }
/* Amber light from the top corner, the headline in the app's own type, the 69% the one big figure. */
body:has(.otf) { background: radial-gradient(90% 520px at 0 0, color-mix(in srgb, var(--ot-accent) 14%, transparent), transparent 70%) no-repeat, var(--ot-bg); }
.otf-brand { display: flex; align-items: center; gap: 10px; font: 700 var(--ot-text-xl)/1 var(--ot-font-head); color: var(--ot-text); }
.otf-mark { flex: none; }
.otf h1 { margin: 0; font: 700 var(--ot-text-big)/0.95 var(--ot-font-head); text-wrap: balance; }
.otf-lede { color: var(--ot-text-2); font-size: var(--ot-text-md); }
.otf-works { color: var(--ot-muted); font-size: var(--ot-text-sm); font-weight: 600; }
.otf-primary, .otf-secondary { display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 50px; border-radius: var(--ot-radius-md); font: inherit; font-weight: 700; text-decoration: none; text-align: center; box-sizing: border-box; padding: 6px 14px; cursor: pointer; }
.otf-primary { background: var(--ot-accent); color: var(--ot-accent-ink); border: 0; }
.otf-secondary { background: var(--ot-surface); color: var(--ot-text); border: 1px solid var(--ot-line-strong); }
.otf-secondary small { font-weight: 400; color: var(--ot-muted); }
.otf-note { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otf-failed { margin: 0 0 12px; padding: 12px 14px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-surface); }
.otf-failed a { color: var(--ot-accent-text); font-weight: 700; display: inline-block; min-height: 32px; }
.otf-post-a { fill: var(--ot-accent-mark); } .otf-post-b { fill: var(--ot-text); }
.otf .otf-free { margin-top: -4px; min-height: calc(1.5 * (var(--ot-text-base) + var(--ot-text-sm))); } .otf-free { color: var(--ot-text); font-size: var(--ot-text-base); }
.otf-free small { display: block; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otf-shot { position: relative; width: 100%; max-width: 390px; align-self: center; margin-top: 6px; }
.otf-clip { position: absolute; inset: 0; width: 100%; height: 100%; border-radius: var(--ot-radius-lg); opacity: 0; } .otf-clip[data-started="true"] { opacity: 1; }
.otf-clip-stop { position: absolute; right: 8px; bottom: 8px; width: 44px; height: 44px; display: flex; align-items: center; justify-content: center; padding: 0; border: 0; border-radius: 50%; background: rgba(20, 14, 12, 0.78); color: rgb(248, 241, 230); cursor: pointer; }
.otf-picture { display: block; width: 100%; height: auto; border-radius: var(--ot-radius-lg); box-shadow: 0 0 0 1px var(--ot-line), 0 40px 70px -30px rgba(0, 0, 0, 0.6); background: var(--ot-surface); }
.otf-result { border-radius: var(--ot-radius-lg); background: linear-gradient(var(--ot-raised), var(--ot-surface)); padding: 16px; display: flex; flex-direction: column; gap: 14px; }
.otf-result-lead { display: flex; flex-wrap: wrap; align-items: center; gap: 14px; }
.otf-huge { font-size: var(--ot-text-giant); line-height: 0.85; font-family: var(--ot-font-head); font-weight: 700; color: var(--ot-accent-text); }
.otf-result-lead span { display: flex; flex-direction: column; flex: 1 1 0; }
.otf-result-lead b { line-height: 1; text-wrap: balance; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); color: var(--ot-text); }
.otf-result-lead small { font-size: var(--ot-text-base); color: var(--ot-text-2); }
.otf-result-playoffs { border-top: 1px solid var(--ot-line); padding-top: 12px; display: flex; flex-direction: column; gap: 8px; }
.otf-result-title { color: var(--ot-text-2); font-size: var(--ot-text-base); font-weight: 700; }
.otf-result-numbers { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.otf-result-numbers p { display: flex; flex-direction: column; gap: 2px; }
.otf-result-numbers span { overflow-wrap: anywhere; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otf-big { font: 700 var(--ot-text-display)/1 var(--ot-font-head); color: var(--ot-muted); }
.otf-big-yes { color: var(--ot-accent-text); }
.otf-result-print { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otf-result-print a { display: inline-flex; align-items: center; min-height: 32px; }
/* The page as built, before it knows it is on a phone, has the button too. */
@media (pointer: coarse) { .otf-chrome { display: none; } .otf-phone a { padding: 13px 0; } }
@media (pointer: coarse) { .otf-result-print a { min-height: 44px; } }
.otf-card-number { margin-top: 8px !important; grid-column: 1 / -1; color: var(--ot-text); font-weight: 700; font-size: var(--ot-text-base); }
.otf-card-number small { display: block; color: var(--ot-muted); font-weight: 400; font-size: var(--ot-text-sm); }
.otf-actions { display: flex; flex-direction: column; gap: 10px; }
.otf-covers h2 { margin: 8px 0 12px; font: 700 var(--ot-text-title)/1 var(--ot-font-head); }
.otf-covers ul { padding: 0; list-style: none; display: flex; flex-direction: column; gap: 10px; }
.otf-show { background: var(--ot-surface); border-radius: var(--ot-radius-lg); padding: 16px; display: flex; flex-direction: column; gap: 14px; color: var(--ot-text-2); font-size: var(--ot-text-base); }
.otf-show h3 { margin: 0; font: 700 var(--ot-text-xl)/1.1 var(--ot-font-head); color: var(--ot-text); text-wrap: balance; }
.otf-show p { margin: 6px 0 0; }
.otf-show-picture img { display: block; width: 100%; height: auto; border-radius: var(--ot-radius-md); }
.otf-show-picture .otf-shot-light { display: none; }
@media (prefers-color-scheme: light) { :root:not([data-theme="dark"]) .otf-show-picture .otf-shot-dark { display: none; } :root:not([data-theme="dark"]) .otf-show-picture .otf-shot-light { display: block; } }
:root[data-theme="light"] .otf-show-picture .otf-shot-dark { display: none; } :root[data-theme="light"] .otf-show-picture .otf-shot-light { display: block; }
.otf-covers .otf-more { margin-top: 18px; gap: 0; }
.otf-more li { display: grid; align-content: start; grid-template-columns: 28px 1fr; column-gap: 12px; padding: 12px 0; border-top: 1px solid var(--ot-line); color: var(--ot-text-2); font-size: var(--ot-text-base); }
.otf-more li:first-child { border-top: 0; }
.otf-icon { grid-row: 1 / span 2; color: var(--ot-accent-mark); margin-top: 2px; }
.otf-covers strong { color: var(--ot-text); font-size: var(--ot-text-base); }
.otf-limits { margin-top: 12px !important; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otf-phone { color: var(--ot-text-2); font-size: var(--ot-text-base); }
.otf-again { display: flex; flex-direction: column; gap: 14px; }
.otf-key summary { cursor: pointer; color: var(--ot-text-2); min-height: 44px; display: flex; align-items: center; }
.otf-key form { display: flex; flex-direction: column; gap: 12px; padding: 4px 0 8px; }
.otf-key label { display: flex; flex-direction: column; gap: 6px; font-weight: 600; font-size: var(--ot-text-sm); }
.otf-key small { font-weight: 400; color: var(--ot-muted); }
.otf-key input { height: 48px; border-radius: var(--ot-radius-md); border: 1px solid var(--ot-field); background: var(--ot-inset); color: var(--ot-text); padding: 0 14px; font: inherit; font-size: var(--ot-text-md); }
.otf-problem { color: var(--ot-bad); font-size: var(--ot-text-sm); }
.otf-foot { border-top: 1px solid var(--ot-line); padding-top: 14px; display: flex; flex-direction: column; gap: 8px; }
.otf-facts { padding: 0; list-style: none; display: flex; flex-direction: column; gap: 4px; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otf-links { display: flex; flex-wrap: wrap; gap: 4px 6px; }
.otf-links a { display: inline-flex; align-items: center; min-height: 44px; padding: 0 10px 0 0; font-size: var(--ot-text-base); }
/* An iPad, or a phone held sideways: the frame is as wide as on the other pages and the cards stand in two columns, the odd one out across the full width. */
@media (min-width: 700px) and (max-width: 899px) {
  .otf { max-width: 1080px; padding: 32px 32px 48px; }
  .otf-intro { max-width: 560px; }
  .otf-actions { flex-direction: row; } .otf-actions > a { flex: 1; }
  .otf-covers ul.otf-shows { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  .otf-show:last-child { grid-column: 1 / -1; display: grid; grid-template-columns: 1fr 1fr; align-items: center; column-gap: 32px; }
  .otf-covers .otf-more { display: grid; grid-template-columns: 1fr 1fr; column-gap: 32px; }
  .otf-more li:nth-child(2) { border-top: 0; }
  .otf-more li:last-child { grid-column: 1 / -1; }
}
@media (min-width: 900px) {
  .otf { max-width: 1120px; display: grid; grid-template-columns: 1fr 390px; column-gap: 72px; row-gap: 28px; grid-template-rows: auto auto 1fr; align-content: start; align-self: flex-start; padding: 64px 32px 56px; }
  .otf > * { order: 0; }
  .otf-top { grid-column: 1 / -1; grid-row: 1; }
  .otf-intro { grid-column: 1; grid-row: 2; }
  .otf h1 { font-size: var(--ot-text-giant); }
  .otf-lede { font-size: var(--ot-text-lg); max-width: 520px; }
  .otf-intro { gap: 16px; }
  .otf-shot { grid-column: 2; grid-row: 2 / span 2; margin-top: 0; align-self: start; }
  .otf-actions { grid-column: 1; grid-row: 3; flex-direction: row; align-self: start; margin-top: -12px; }
  .otf-actions > a { flex: 1; }
  .otf-result, .otf-covers, .otf-phone, .otf-again, .otf-foot { grid-column: 1 / -1; }
  .otf-result { padding: 28px 32px 20px; display: grid; grid-template-columns: auto auto; justify-content: start; column-gap: 72px; row-gap: 12px; align-items: center; }
  .otf-result-lead b { font-size: var(--ot-text-display); }
  .otf-result-playoffs { border-top: 0; padding-top: 0; border-left: 1px solid var(--ot-line); padding-left: 56px; }
  .otf-result-numbers { column-gap: 40px; }
  .otf-result-print { grid-column: 1 / -1; border-top: 1px solid var(--ot-line); padding-top: 8px; }
  .otf-covers ul { gap: 24px; }
  .otf-show { display: grid; grid-template-columns: 1fr 1fr; align-items: center; column-gap: 48px; padding: 28px 32px; }
  .otf-show:nth-child(even) .otf-show-text { order: 2; }
  .otf-show-picture { justify-self: center; width: 100%; max-width: 420px; }
  .otf-covers .otf-more { display: grid; grid-template-columns: 1fr 1fr; column-gap: 48px; }
  .otf-more li:nth-child(2) { border-top: 0; }
  .otf-again { flex-direction: row; align-items: flex-start; justify-content: center; gap: 24px; }
  .otf-again .otf-primary { min-width: 320px; padding: 0 24px; }
  .otf-again .otf-note { align-self: center; }
  .otf-again .otf-key summary { white-space: nowrap; }
}
`;
