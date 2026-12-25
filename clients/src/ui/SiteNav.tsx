/**
 * The menu every dashboard page shares: League, Draft, Prep, Results and Guide, in the
 * order of a season's work. Prep and Results hold several pages each (see PageHeader). Absolute paths: the pages are all served
 * under `/app/` on the server's own origin. On a phone (720 px and below) the links sit
 * behind one Menu button on the title's row, closed until it is pressed, so the page
 * starts higher; wider than that they are one row of links.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { ThemeSwitch, ThemeToggle, THEME_SWITCH_CSS } from "./ThemeSwitch";
import type { ProblemFrom } from "../site/problem-from";

export type SitePage =
  | "panel"
  | "practice"
  | "keepers"
  | "board"
  | "league"
  | "scouting"
  | "dynasty"
  | "stats"
  | "strategies"
  | "cheatsheet"
  | "rewind"
  | "guide"
  | "account";

export interface SiteLink {
  readonly page: SitePage;
  readonly href: string;
  readonly label: string;
}

export interface SiteSection {
  /** The menu link: its address is the section's first page. */
  readonly href: string;
  readonly label: string;
  /** The pages of the section, in the order of the row under the header. A section with
   * one page has no row. */
  readonly pages: readonly SiteLink[];
}

/**
 * The menu: five page links, then Account set apart (`SITE_ACCOUNT`). Prep and Results are groups of separate pages. Each page keeps
 * its own address and its own code; the header draws a group as a row of links.
 */
export const SITE_PAGES: readonly SiteSection[] = [
  {
    href: "/app/league/",
    label: "League",
    pages: [{ page: "league", href: "/app/league/", label: "League" }],
  },
  {
    href: "/app/",
    label: "Draft",
    pages: [{ page: "panel", href: "/app/", label: "Draft panel" }],
  },
  {
    href: "/app/board/",
    label: "Prep",
    pages: [
      { page: "board", href: "/app/board/", label: "Board" },
      { page: "practice", href: "/app/practice/", label: "Practice" },
      { page: "keepers", href: "/app/keepers/", label: "Keepers" },
      { page: "scouting", href: "/app/scouting/", label: "Scouting" },
      { page: "cheatsheet", href: "/app/cheatsheet/", label: "Sheet" },
    ],
  },
  {
    href: "/app/stats/",
    label: "Results",
    pages: [
      { page: "stats", href: "/app/stats/", label: "How it did" },
      { page: "strategies", href: "/app/strategies/", label: "Strategies" },
      { page: "rewind", href: "/app/rewind/", label: "Your past draft" },
    ],
  },
  {
    href: "/app/guide/",
    label: "Guide",
    pages: [{ page: "guide", href: "/app/guide/", label: "Guide" }],
  },
];

/** The last menu link, set apart from the five page links: who you are and your settings.
 * Not a section: it has no pages of its own to list. */
export const SITE_ACCOUNT: SiteLink = { page: "account", href: "/app/account/", label: "Account" };
/** The report page: the footer's last link goes to it with `?from=` the page it is on. */
export const PROBLEM_HREF = "/app/problem/";

/** The links every page's footer carries: the pages kept out of the menu. One list here,
 * beside `SITE_PAGES`; the plain-HTML pages (guide, privacy, terms) repeat it and a test
 * compares them. */
export const SITE_FOOTER: readonly { readonly href: string; readonly label: string }[] = [
  { href: "/app/dynasty/", label: "Dynasty trades" },
  { href: "/app/privacy/", label: "Privacy" },
  { href: "/app/terms/", label: "Terms" },
  { href: PROBLEM_HREF, label: "Report a problem" },
];

/** Every page of the site that has a SitePage name: the menu's pages, then Dynasty. */
export const ALL_PAGES: readonly SiteLink[] = [
  ...SITE_PAGES.flatMap((section) => section.pages),
  { page: "dynasty", href: "/app/dynasty/", label: "Dynasty trades" },
  SITE_ACCOUNT,
];

/** The menu section a page belongs to (none for Dynasty, the account page and the like). */
export function sectionOf(page: SitePage | null): SiteSection | null {
  if (page === null) return null;
  return SITE_PAGES.find((section) => section.pages.some((p) => p.page === page)) ?? null;
}

/** A phone on its side: little height for anything over the page. */
export const SIDEWAYS = "(min-width: 641px) and (max-height: 450px)";

/** CSS for the menu; each page adds it to its own styles. */
export const SITE_NAV_CSS = `
.ot-sitenav { display: flex; flex-wrap: wrap; gap: 2px; font-size: var(--ot-text-sm); max-width: 100%; }
.ot-sitenav-list { display: flex; flex-wrap: wrap; gap: 2px; }
.ot-sitenav a { display: inline-flex; align-items: center; min-height: 40px; padding: 0 10px; border-radius: var(--ot-radius-md); color: var(--ot-text-2, #e4d8c8); text-decoration: none; font-weight: 500; white-space: nowrap; }
.ot-sitenav a.ot-sitenav-account { margin-left: 10px; position: relative; }
.ot-sitenav a.ot-sitenav-account::before { content: ""; position: absolute; left: -6px; top: 10px; bottom: 10px; width: 1px; background: var(--ot-line-strong); }
.ot-sitenav a:hover { color: var(--ot-text, #f8f1e6); background: var(--ot-raised, #33251f); }
.ot-sitenav a[aria-current="page"] { color: var(--ot-text, #f8f1e6); background: var(--ot-raised, #33251f); font-weight: 650; box-shadow: inset 0 -2px 0 var(--ot-accent-mark, #ffb224); }
.ot-sitenav a:focus-visible, .ot-sitenav button.ot-sitenav-btn:focus-visible { outline: 2px solid var(--ot-focus, #9cc4ff); outline-offset: -2px; }
.ot-sitenav button.ot-sitenav-btn { display: none; }
@media (max-width: 720px) {
  .ot-sitenav { display: contents; }
  .ot-sitenav button.ot-sitenav-btn { display: inline-flex; align-items: center; justify-content: center; gap: 8px; width: auto; height: auto; min-height: 44px; min-width: 44px; padding: 0 14px; margin-left: auto; align-self: center; border: 1px solid var(--ot-line-strong, #3a4552); border-radius: var(--ot-radius-md); background: var(--ot-btn, #33251f); box-shadow: var(--ot-btn-shadow, none); color: var(--ot-text, #f8f1e6); font: inherit; font-weight: 600; cursor: pointer; }
  .ot-sitenav-list { display: none; flex-basis: 100%; flex-direction: column; flex-wrap: nowrap; gap: var(--ot-space-2, 8px); }
  .ot-sitenav-list.is-open { display: flex; }
  .ot-sitenav-list a { min-height: 44px; padding: 0 12px; }
  .ot-sitenav-list a.ot-sitenav-account { margin: 6px 0 0; border-top: 1px solid var(--ot-line); border-radius: 0 0 var(--ot-radius-md) var(--ot-radius-md); }
  .ot-sitenav a.ot-sitenav-account::before { display: none; }
}
/* A contrast theme drops the fill, the shadow and the shade that mark the page you are on. */
@media (forced-colors: active) { :is(.ot-sitenav, .ot-sitefoot) a[aria-current="page"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
.ot-sitefoot { display: flex; flex-wrap: wrap; gap: 2px 4px; justify-content: center; margin-top: var(--ot-space-4, 16px); padding-top: var(--ot-space-3, 12px); border-top: 1px solid var(--ot-line, #2a323c); font-size: var(--ot-text-sm); }
.ot-sitefoot a { display: inline-flex; align-items: center; min-height: 44px; padding: 0 12px; color: var(--ot-muted, #9aa6b2); text-decoration: none; }
/* A phone: all four in one row, or two by two where they do not fit; never one left over. */
@media (max-width: 520px) { .ot-sitefoot { gap: 2px 0; justify-content: space-between; } .ot-sitefoot a { padding: 0 var(--ot-space-1, 4px); } }
@media (max-width: 374px) { .ot-sitefoot { display: grid; grid-template-columns: 1fr 1fr; } .ot-sitefoot a { justify-content: center; } }
.ot-sitefoot a:hover { color: var(--ot-text, #f8f1e6); }
.ot-sitefoot a[aria-current="page"] { color: var(--ot-text, #f8f1e6); font-weight: 650; }
@media print { .ot-sitefoot { display: none; } }
${THEME_SWITCH_CSS}`;

/** The folder of a page under /app/ (`/app/` itself is the draft panel): the footer's
 * report link names the page with it. Only letters, from the path alone, never the query
 * or the `#` part; the report page turns a name it doesn't know into "other". Written out
 * here (not `fromForPath`) to keep the footer's few bytes on every page to a minimum. */
const folder = (path: string): string => /^\/app\/([a-z]+)/.exec(path)?.[1] ?? "panel";

/** The small footer on every page: the links that are not in the menu. `current` is the
 * footer page you are on, if it is one of them. */
export function SiteFooter({
  current,
  from,
}: {
  readonly current?: string;
  /** Where "Report a problem" says it was written from: a name from the fixed list. Left
   * out, it comes from the page's folder (never its address after the folder). */
  readonly from?: ProblemFrom;
}): JSX.Element {
  return (
    <footer class="ot-sitefoot" aria-label="More Handcuff pages">
      <div class="ot-theme-foot">
        <ThemeSwitch idPrefix="foot" />
      </div>
      {SITE_FOOTER.map((item) => (
        <a
          key={item.href}
          href={
            item.href === PROBLEM_HREF
              ? `${PROBLEM_HREF}?from=${from ?? folder(typeof location === "undefined" ? "" : location.pathname)}`
              : item.href
          }
          aria-current={item.href === current ? "page" : undefined}
        >
          {item.label}
        </a>
      ))}
    </footer>
  );
}

/** The menu, with the section of the page you are on (`current`) marked; none on a page
 * that is not in it, such as the account page. */
export function SiteNav({ current }: { readonly current: SitePage | null }): JSX.Element {
  const section = sectionOf(current);
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const nav = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!open) return undefined;
    // Escape closes the list and puts focus back on the button, wherever it was.
    const onKey = (event: KeyboardEvent): void => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  return (
    <nav class="ot-sitenav" aria-label="Handcuff pages" ref={nav}>
      <button
        type="button"
        class="ot-sitenav-btn"
        aria-expanded={open}
        aria-controls="ot-sitenav-list"
        ref={button}
        onClick={() => setOpen(!open)}
      >
        Menu
      </button>
      <div id="ot-sitenav-list" class={open ? "ot-sitenav-list is-open" : "ot-sitenav-list"}>
        {SITE_PAGES.map((item) => (
          <a key={item.href} href={item.href} aria-current={item === section ? "page" : undefined}>
            {item.label}
          </a>
        ))}
        <a
          href={SITE_ACCOUNT.href}
          class="ot-sitenav-account"
          aria-current={current === "account" ? "page" : undefined}
        >
          {SITE_ACCOUNT.label}
        </a>
        <div class="ot-theme-menu">
          <ThemeSwitch idPrefix="menu" />
        </div>
      </div>
      <ThemeToggle />
    </nav>
  );
}
