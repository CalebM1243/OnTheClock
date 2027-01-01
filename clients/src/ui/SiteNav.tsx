/**
 * The menu every dashboard page shares: League, Draft, Prep, Players and Guide.
 * Prep and Players hold several pages each (see PageHeader). Absolute paths: the pages are all served
 * under `/app/` on the server's own origin. Wider than a phone they are one row of links
 * on the title's row; on a phone they are a bar at the bottom of the screen (`SiteBar`),
 * with Account in Guide's place (Guide moves to the footer).
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { browserStore } from "../site/browser-store";
import { Brand } from "../site/Brand";
import { Icon, type IconName } from "../site/Icon";
import { openJump, watchJumpKeys } from "../site/jump-open";
import { openedPage } from "../site/lately-pages";
import { HelpButton } from "../site/help-button";
import { SeeAlsoSlot, type LeagueLinks } from "../site/see-also-slot";
import { addressOf } from "../site/page-address";
import { FOOTER, MENU } from "../site/page-menu-rows";
import { wasSignedIn } from "../site/signed-in-note";
import { hasNews } from "../site/whats-new";
import { ThemeSwitch, ThemeToggle, THEME_SWITCH_CSS } from "./ThemeSwitch";
import type { ProblemFrom } from "../site/problem-from";

/** A page's name: its folder under /app/, and "panel" for the front one. */
export type SitePage = string;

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

// Each page says its own place in the menu and the footer (dashboard/<page>/page.json).
const IN_MENU = MENU.map(([folder, label, section]) => ({
  link: { page: folder || "panel", href: addressOf(folder), label },
  section,
}));

/** The menu's sections, in its order. */
const SECTIONS = ["League", "Draft", "Prep", "Players", "Guide"];

const sectionCalled = (label: string): SiteSection => {
  const pages = IN_MENU.filter((m) => m.section === label).map((m) => m.link);
  return { href: pages[0]?.href ?? "/app/", label, pages };
};

/**
 * The menu: five page links, then Account set apart (`SITE_ACCOUNT`). Prep and Players are groups of separate pages. Each page keeps
 * its own address and its own code; the header draws a group as a row of links.
 */
export const SITE_PAGES: readonly SiteSection[] = SECTIONS.map(sectionCalled);

/** The pages about how the advice did: they keep their row of links to each other, and are
 * reached from the footer, Everything, the Guide and Account, not from the menu. */
const HOW_IT_DID = sectionCalled("How it did");

/** The last menu link, set apart from the five page links: who you are and your settings.
 * Not a section: it has no pages of its own to list. */
export const SITE_ACCOUNT: SiteLink = {
  page: "account",
  href: "/app/account/",
  label: "Account",
};
/** The page that lists all of them, linked after the sections. */
export const SITE_ALL = { href: "/app/all/", label: "Everything" };
/** The report page: the footer's last link goes to it with `?from=` the page it is on. */
export const PROBLEM_HREF = "/app/problem/";

/** The links every page's footer carries: the pages kept out of the menu, and Contact. The
 * plain-HTML pages (guide, privacy, terms) repeat it and a test compares them. */
export const SITE_FOOTER: readonly { readonly href: string; readonly label: string }[] = FOOTER.map(
  ([href, label]) => ({ href, label }),
);

/** Every page of the site that has a SitePage name: the menu's pages, then those outside
 * its sections (Dynasty, Account). */
export const ALL_PAGES: readonly SiteLink[] = [
  ...[...SITE_PAGES, HOW_IT_DID].flatMap((section) => section.pages),
  ...IN_MENU.filter((m) => m.section === "").map((m) =>
    m.link.page === SITE_ACCOUNT.page ? SITE_ACCOUNT : m.link,
  ),
];

/** The group a page belongs to (none for Dynasty, the account page and the like). */
export function sectionOf(page: SitePage | null): SiteSection | null {
  if (page === null) return null;
  const has = (section: SiteSection): boolean => section.pages.some((p) => p.page === page);
  return SITE_PAGES.find(has) ?? (has(HOW_IT_DID) ? HOW_IT_DID : null);
}

/** A phone on its side: little height for anything over the page. */
export const SIDEWAYS = "(min-width: 641px) and (max-height: 450px)";
/** A phone held upright: what the header and the tabs say isn't drawn again as a title. */
export const UPRIGHT = "(max-width: 640px), (max-width: 720px) and (min-height: 451px)";
/** A phone: narrow, or a touch screen on its side. */
export const PHONE = "(max-width: 720px), (max-height: 450px) and (pointer: coarse)";
/** A narrow page with little height and a mouse: a computer zoomed far in. */
const ZOOMED = "(max-width: 720px) and (max-height: 400px) and (pointer: fine)";
/** A touch screen on its side, wide enough for a word beside each picture. An iPhone page
 * zoomed to 150% has as little height, but only 260 px of width. */
const TURNED = "(min-width: 480px) and (max-height: 450px) and (pointer: coarse)";
const SAFE = "env(safe-area-inset-bottom, 0px)";

/** CSS for the menu; each page adds it to its own styles. */
// The bar's links are placed from the top, not centred: a page can be painted with a link's
// icon before its label has been read, and a centred icon then jumps up as the label comes.
export const SITE_NAV_CSS = `
.ot-sitenav { display: flex; flex-wrap: wrap; gap: 2px; font-size: var(--ot-text-sm); max-width: 100%; }
.ot-sitenav-list { display: flex; flex-wrap: wrap; gap: 2px; }
.ot-sitenav a { display: inline-flex; align-items: center; min-height: 40px; padding: 0 10px; border-radius: var(--ot-radius-md); color: var(--ot-text-2, #e4d8c8); text-decoration: none; font-weight: 500; white-space: nowrap; }
.ot-sitenav a.ot-sitenav-account { margin-left: 10px; position: relative; }
.ot-sitenav a.ot-sitenav-account::before { content: ""; position: absolute; left: -6px; top: 10px; bottom: 10px; width: 1px; background: var(--ot-line-strong); }
.ot-sitenav a:hover { color: var(--ot-text, #f8f1e6); background: var(--ot-raised, #33251f); }
.ot-sitenav a[aria-current="page"] { color: var(--ot-text, #f8f1e6); background: var(--ot-raised, #33251f); font-weight: 650; box-shadow: inset 0 -2px 0 var(--ot-accent-mark, #ffb224); }
.ot-jump-open { display: inline-flex; align-items: center; gap: 6px; height: 32px; margin: 4px 0 4px 10px; padding: 0 10px; border: 1px solid var(--ot-line); border-radius: var(--ot-radius-pill, 999px); background: transparent; color: var(--ot-muted); font: inherit; cursor: pointer; }
.ot-jump-open:hover { color: var(--ot-text); border-color: var(--ot-line-strong); background: var(--ot-raised); }
.ot-jump-open:focus-visible { outline: 2px solid var(--ot-focus, #9cc4ff); outline-offset: 2px; }
@media (max-width: 1100px) { .ot-jump-open { width: 40px; height: 40px; margin: 0 0 0 4px; padding: 0; justify-content: center; border-color: transparent; color: var(--ot-text-2); } .ot-jump-open span { display: none; } }
@media print { .ot-jump-open { display: none; } }
.ot-help { position: relative; display: inline-flex; flex: none; align-items: center; justify-content: center; width: 40px; height: 40px; margin: 0 0 0 4px; padding: 0; border: 0; background: transparent; color: var(--ot-text-2); font: 700 var(--ot-text-base)/1 var(--ot-font-head); cursor: pointer; }
.ot-help::before { content: ""; position: absolute; width: 20px; height: 20px; border: 1.5px solid currentColor; border-radius: 50%; }
.ot-help:hover { color: var(--ot-text); }
.ot-help:focus-visible { outline: 2px solid var(--ot-focus, #9cc4ff); outline-offset: -2px; }
.ot-help:disabled { visibility: hidden; }
@media print { .ot-help { display: none; } }
.ot-sitenav a:focus-visible, .ot-bar a:focus-visible { outline: 2px solid var(--ot-focus, #9cc4ff); outline-offset: -2px; }
.ot-bar, .ot-sitefoot-more, .ots-here { display: none; }
.ot-newdot { width: 6px; height: 6px; flex: none; border-radius: 50%; background: var(--ot-accent-mark); }
.ot-sitenav .ot-newdot { margin-left: 5px; align-self: center; position: relative; top: -6px; }
.ot-bar .ot-newdot { position: absolute; top: 9px; left: calc(50% + 12px); }
@media (forced-colors: active) { .ot-newdot { background: CanvasText; forced-color-adjust: none; } }
/* An upright phone, someone who already uses the app (data-known, theme-init.js): the header
   says where you are beside the mark, not our name, and the page doesn't say it again. */
@media ${UPRIGHT} {
  :root[data-known] :is(.ots-header[data-here] .ot-brand-name, .ots-title[data-said]:not(:has(p)), .ots-title[data-said] h1) { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  :root[data-known] .ots-title[data-said] p { margin-top: 0; }
  :root[data-known] .ots-header:not(:has(~ * .otl-headpick)) .ots-here { display: block; margin-left: 8px; font: 700 min(var(--ot-text-title), 12vw)/1 var(--ot-font-head); color: var(--ot-text); white-space: nowrap; }
}
@media ${PHONE} {
  /* A phone keeps only search from the menu (the bottom bar has the pages): 44 px, at the header's end,
     clear of a notch when the phone lies on its side. */
  .ot-sitenav { margin-left: auto; }
  .ot-sitenav > :not(.ot-jump-open, .ot-help) { display: none; }
  .ot-sitenav .ot-help { width: 44px; height: 44px; margin: 0; }
  .ot-sitenav .ot-jump-open { width: 44px; height: 44px; margin: 0 min(0px, env(safe-area-inset-right, 0px) - 10px) 0 0; color: var(--ot-text-2); }
  footer.ot-sitefoot { display: grid; grid-template-columns: repeat(2, minmax(0, 200px)); justify-content: center; gap: 0 var(--ot-space-3, 12px); }
  .ot-sitefoot a { justify-content: center; text-align: center; }
  .ot-sitefoot a:last-of-type:nth-of-type(odd), .ot-sitefoot-mark, .ot-theme-foot { grid-column: 1 / -1; }
  /* Signed in, the color switch is a card on the account page. */
  .ot-sitefoot-fold:not(.ot-sitefoot-account) .ot-theme-foot, .ots-frame:has(.ota-colors) .ot-theme-foot { display: none; }
  /* Signed in, the foot is one row until "More links" opens the rest in place. */
  .ot-sitefoot-more { display: inline-flex; align-items: center; justify-content: center; min-height: 44px; padding: 0 var(--ot-space-1, 4px); border: 0; background: none; color: var(--ot-muted); font: inherit; cursor: pointer; }
  footer.ot-sitefoot-fold:not([data-open]) { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 var(--ot-space-1, 4px); }
  /* Among three links in one row, Everything is the size of its neighbours. */
  footer.ot-sitefoot-fold a[href="/app/all/"]:not([aria-current]) { font-size: var(--ot-text-sm); color: var(--ot-muted, #9aa6b2); }
  .ot-sitefoot-fold:not([data-open]) :is(.ot-sitefoot-mark, a[data-folds]) { display: none; }
  .ot-sitefoot-fold[data-open] .ot-sitefoot-more { grid-column: 1 / -1; }
  .ot-bar { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); position: fixed; left: 0; right: 0; bottom: 0; z-index: 20; height: calc(68px + ${SAFE}); padding: 0 env(safe-area-inset-right, 0px) ${SAFE} env(safe-area-inset-left, 0px); box-sizing: border-box; background: var(--ot-surface); border-top: 1px solid var(--ot-line); }
  .ot-bar a { position: relative; display: flex; flex-direction: column; align-items: center; padding-top: calc((37px - 1.2em) / 2); gap: 4px; min-width: 0; border-top: 3px solid transparent; color: var(--ot-muted); font-size: min(var(--ot-text-xs), 4vw); line-height: 1.2; text-decoration: none; white-space: nowrap; }
  .ot-bar a[aria-current="page"] { color: var(--ot-text); font-weight: 700; border-top-color: var(--ot-accent-mark); }
  .ot-bar + .ot-sitefoot { padding-bottom: calc(68px + ${SAFE}); }
  html:has(.ot-bar) { scroll-padding-bottom: calc(76px + ${SAFE}); }
  body:has(.ot-bar) :is(.otl-whatsnew, .otl-analyze-bar:is(.otl-picking, .otl-tt-bar)) { bottom: calc(68px + ${SAFE}); }
  /* The app bar below already keeps clear of the home indicator. */
  body:has(.ot-bar) .otl-analyze-bar:is(.otl-picking, .otl-tt-bar) { padding-bottom: var(--ot-space-3); }
  body:has(.ot-bar) .ots-frame .otl-go:not(.otl-send-row *) { bottom: calc(68px + ${SAFE}); }
  /* With the keyboard up the bar would float over the field being typed in. */
  body:has(input:not([type="checkbox"], [type="radio"], [type="range"], [type="button"], [type="submit"]):focus, textarea:focus) .ot-bar { display: none; }
}
/* The bar is glass: the page shows through it, blurred, as it passes under. Solid where the
   browser can't blur or the person asks for less see-through. */
@media ${PHONE} {
  @supports ((-webkit-backdrop-filter: blur(1px)) or (backdrop-filter: blur(1px))) {
    .ot-bar { background: color-mix(in srgb, var(--ot-surface) 74%, transparent); -webkit-backdrop-filter: blur(18px) saturate(1.6); backdrop-filter: blur(18px) saturate(1.6); }
  }
}
@media (prefers-reduced-transparency: reduce), (forced-colors: active) { .ot-bar { background: var(--ot-surface); -webkit-backdrop-filter: none; backdrop-filter: none; } }
@media ${TURNED} {
  .ot-bar { height: calc(48px + ${SAFE}); }
  .ot-bar a { flex-direction: row; justify-content: center; gap: 6px; padding-top: 0; }
  .ot-bar + .ot-sitefoot { padding-bottom: calc(48px + ${SAFE}); }
  html:has(.ot-bar) { scroll-padding-bottom: calc(56px + ${SAFE}); }
  body:has(.ot-bar) :is(.otl-whatsnew, .otl-analyze-bar:is(.otl-picking, .otl-tt-bar)) { bottom: calc(48px + ${SAFE}); }
  body:has(.ot-bar) .ots-frame .otl-go:not(.otl-send-row *) { bottom: calc(48px + ${SAFE}); }
}
/* A laptop at 300 or 400% zoom: too few lines for a bar over the page, so it ends the page. */
@media ${ZOOMED} {
  .ot-bar { position: static; margin-top: var(--ot-space-4, 16px); }
  .ot-bar + .ot-sitefoot { padding-bottom: 0; }
  html:has(.ot-bar) { scroll-padding-bottom: 0; }
}
/* A contrast theme drops the fill, the shadow and the shade that mark the page you are on. */
@media (forced-colors: active) { :is(.ot-sitenav, .ot-bar, .ot-sitefoot) a[aria-current="page"] { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
.ot-sitefoot { display: flex; flex-wrap: wrap; gap: 2px 4px; justify-content: center; margin-top: var(--ot-space-4, 16px); padding-top: var(--ot-space-3, 12px); border-top: 1px solid var(--ot-line, #2a323c); font-size: var(--ot-text-sm); }
.ot-sitefoot-mark { display: flex; justify-content: center; width: 100%; margin: 0 0 var(--ot-space-1, 4px); }
/* While the page waits for its first answer its foot isn't drawn: under the grey shapes it would
 * jump away when the answer comes. */
.ots-frame:has(.ots-skel) .ot-sitefoot { visibility: hidden; }
.ot-sitefoot a { display: inline-flex; align-items: center; min-height: 44px; padding: 0 12px; color: var(--ot-muted, #9aa6b2); text-decoration: none; }
/* Body size where it fits (not on the narrowest phone with large text). */
@media (min-width: 360px) { .ot-sitefoot a[href="/app/all/"] { font-size: var(--ot-text-base); color: var(--ot-text-2); } }
/* A phone: all four in one row, or two by two where they do not fit; never one left over. */
@media (max-width: 520px) { .ot-sitefoot { gap: 2px 0; justify-content: space-between; } .ot-sitefoot a { padding: 0 var(--ot-space-1, 4px); } }
@media (max-width: 374px) { .ot-sitefoot { display: grid; grid-template-columns: 1fr 1fr; } .ot-sitefoot a { justify-content: center; } }
.ot-sitefoot a:hover { color: var(--ot-text, #f8f1e6); }
.ot-sitefoot a[aria-current="page"] { color: var(--ot-text, #f8f1e6); font-weight: 650; }
@media print { .ot-sitefoot, .ot-bar { display: none !important; } }
${THEME_SWITCH_CSS}`;

const BAR_ICONS: Partial<Record<SitePage, IconName>> = {
  league: "swords",
  panel: "list-ordered",
  board: "clipboard-list",
  today: "shirt",
  account: "users",
};

/** The phone's five places: the menu's sections but Guide, then Account. */
export const BAR_PAGES: readonly (SiteLink | SiteSection)[] = [
  ...SITE_PAGES.filter((section) => section.label !== "Guide"),
  SITE_ACCOUNT,
];

/** Whether to put the dot beside Account: something big went in and What's new has not
 * been opened since (never on that page itself). */
function useNews(): boolean {
  const [news] = useState(() => {
    const store = typeof location === "undefined" ? null : browserStore();
    if (store === null || location.pathname.startsWith("/app/new")) return false;
    return hasNews(store, new Date());
  });
  return news;
}

export function NewsDot(): JSX.Element {
  return <span class="ot-newdot" role="img" aria-label="Something new" />;
}

/** The bar at the bottom of a phone, marking where this address is, or `page`, which the
 * first screen names: at the build there is no address. */
export function SiteBar({ page }: { readonly page?: SitePage | null }): JSX.Element {
  const path = typeof location === "undefined" ? "" : location.pathname;
  const here =
    page ?? ALL_PAGES.find((p) => p.href === path || p.href === `${path}/`)?.page ?? null;
  const section = sectionOf(here);
  const news = useNews();
  return (
    <nav class="ot-bar" aria-label="Handcuff places">
      {BAR_PAGES.map((item) => {
        const first = "pages" in item ? item.pages[0]?.page : item.page;
        const current = "pages" in item ? item === section : item.page === here;
        return (
          <a key={item.href} href={item.href} aria-current={current ? "page" : undefined}>
            <Icon name={BAR_ICONS[first ?? "account"] ?? "users"} size={23} />
            {item.label}
            {news && item === SITE_ACCOUNT && <NewsDot />}
          </a>
        );
      })}
    </nav>
  );
}

/** The folder of a page under /app/ (`/app/` itself is the draft panel): the footer's
 * report link names the page with it. Only letters, from the path alone, never the query
 * or the `#` part; the report page turns a name it doesn't know into "other". Written out
 * here (not `fromForPath`) to keep the footer's few bytes on every page to a minimum. */
const folder = (path: string): string => /^\/app\/([a-z-]+)/.exec(path)?.[1] ?? "panel";

/** What a signed-in person's phone keeps in sight; the rest is behind "More links". */
const IN_SIGHT: ReadonlySet<string> = new Set([SITE_ALL.href, PROBLEM_HREF]);

/** Whether the phone's foot folds, and whether it is opened. Opening moves focus to the
 * first link that appears, which lies above the button that was pressed. */
function useFold() {
  const [folds] = useState(() => {
    const store = typeof location === "undefined" ? null : browserStore();
    return store !== null && wasSignedIn(store);
  });
  const [open, setOpen] = useState(false);
  const foot = useRef<HTMLElement>(null);
  useEffect(() => {
    if (open) foot.current?.querySelector<HTMLElement>("a[data-folds]")?.focus();
  }, [open]);
  return { folds, open, foot, toggle: () => setOpen(!open) };
}

/** The one footer of every page: the name, then where to read more and get help. `current` is the
 * footer page you are on, if it is one of them. */
export function SiteFooter({
  current,
  from,
  lead,
  league,
}: {
  readonly current?: string;
  /** The League page's own pages, for "See also". */
  readonly league?: LeagueLinks | undefined;
  /** What the footer opens with: where a page's data is from, if its source asks for that. */
  readonly lead?: ComponentChildren;
  /** Where "Report a problem" says it was written from: a name from the fixed list. Left
   * out, it comes from the page's folder (never its address after the folder). */
  readonly from?: ProblemFrom;
}): JSX.Element {
  const fold = useFold();
  const names = ["ot-sitefoot"];
  if (current === SITE_ACCOUNT.href) names.push("ot-sitefoot-account");
  if (fold.folds) names.push("ot-sitefoot-fold");
  return (
    <>
      <SiteBar />
      <footer
        ref={fold.foot}
        class={names.join(" ")}
        data-open={fold.open || undefined}
        aria-label="More Handcuff pages"
      >
        {lead ? <p class="ot-sitefoot-lead">{lead}</p> : null}
        <SeeAlsoSlot
          view={from?.startsWith("league-") ? from.slice(7) : undefined}
          league={league}
        />
        <div class="ot-theme-foot">
          <ThemeSwitch idPrefix="foot" />
        </div>
        <p class="ot-sitefoot-mark">
          <Brand at="foot" />
        </p>
        {SITE_FOOTER.map((item) => (
          <a
            key={item.href}
            href={
              item.href === PROBLEM_HREF
                ? `${PROBLEM_HREF}?from=${from ?? folder(typeof location === "undefined" ? "" : location.pathname)}`
                : item.href
            }
            aria-current={item.href === current ? "page" : undefined}
            data-folds={IN_SIGHT.has(item.href) ? undefined : true}
          >
            {item.label}
          </a>
        ))}
        {fold.folds && (
          <button
            type="button"
            class="ot-sitefoot-more"
            aria-expanded={fold.open}
            onClick={fold.toggle}
          >
            More links
          </button>
        )}
      </footer>
    </>
  );
}

/** The menu, with the section of the page you are on (`current`) marked; none on a page
 * that is not in it, such as the account page. */
export function SiteNav({ current }: { readonly current: SitePage | null }): JSX.Element {
  const section = sectionOf(current);
  const news = useNews();
  useEffect(() => watchJumpKeys(), []);
  useEffect(() => {
    // The League page reports its own tabs.
    if (current !== null && current !== "league") openedPage(location.pathname);
  }, []);
  return (
    <nav class="ot-sitenav" aria-label="Handcuff pages">
      <div class="ot-sitenav-list">
        {SITE_PAGES.map((item) => (
          <a key={item.href} href={item.href} aria-current={item === section ? "page" : undefined}>
            {item.label}
          </a>
        ))}
        <a href={SITE_ALL.href}>{SITE_ALL.label}</a>
        <a
          href={SITE_ACCOUNT.href}
          class="ot-sitenav-account"
          aria-current={current === "account" ? "page" : undefined}
        >
          {SITE_ACCOUNT.label}
          {news && <NewsDot />}
        </a>
      </div>
      <HelpButton />
      <button
        type="button"
        class="ot-jump-open"
        aria-label="Search or ask"
        title="Search or ask (Ctrl or ⌘ K)"
        onClick={() => openJump()}
      >
        <Icon name="search" size={18} />
        <span>Search or ask</span>
      </button>
      <ThemeToggle />
    </nav>
  );
}
