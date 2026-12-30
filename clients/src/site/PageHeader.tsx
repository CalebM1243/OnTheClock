/**
 * The header every dashboard page starts with: the logo, Handcuff and the site menu,
 * then the page's title (`PageTitle`, the page's one `h1`). One component so every page's
 * header is the same size and shape.
 * A page of a group (Prep, Players) is named by its group, and a row of links to the
 * group's pages sits between the header and the title, in the same place on every page, with the page you are on marked: the pages stay
 * separate, each at its own address.
 */
import type { ComponentChildren, JSX } from "preact";
import { useState, useEffect } from "preact/hooks";

import { Brand } from "./Brand";
import { PageBack } from "./PageBack";
import { PageTitle } from "./PageTitle";
import { useHelp } from "./help-button";
import { browserStore, storageBlocked } from "./browser-store";
import { watchLeaving } from "./left-elsewhere";
import { ALL_PAGES, SITE_ACCOUNT, SiteNav, sectionOf, type SitePage } from "../ui/SiteNav";
import { keepersLast } from "./league-kind";

/** The Board has its `h1` for screen readers only: the players stay within the first
 * screen. */
const TITLE_UNSEEN: readonly (SitePage | null)[] = ["board"];

/** Prep's pages, with Keepers moved to the end for a league that keeps nobody. */
function keepersMoved<T extends { readonly page: SitePage }>(pages: readonly T[]): readonly T[] {
  return [
    ...pages.filter((p) => p.page !== "keepers"),
    ...pages.filter((p) => p.page === "keepers"),
  ];
}

/** A group's links: the hidden ones left out (never the page you are on). */
function useLinks(
  section: ReturnType<typeof sectionOf>,
  page: SitePage | null,
  hide: readonly SitePage[] = [],
) {
  // Decided once: a link never moves while it is looked at.
  const [atEnd] = useState(() => keepersLast(browserStore()));
  const shown = section?.pages.filter((p) => p.page === page || !hide.includes(p.page));
  return section?.label === "Prep" && atEnd ? keepersMoved(shown ?? []) : shown;
}

/** What an upright phone's header says beside the mark, in place of our own name, to someone
 * who already uses the app: the section. On the League page the button with the league's
 * name takes its place (league/LeagueChooser.tsx, ui/SiteNav.tsx). Null: the page keeps our
 * name. */
export function hereOf(page: SitePage | null): string | null {
  if (page === "account") return SITE_ACCOUNT.label;
  return page === "guide" ? null : (sectionOf(page)?.label ?? null);
}

/** Whether an upright phone's header, or the group's row of links, already says this title.
 * The row may say it by its last word: "Sheet", marked there, for "Cheat sheet". */
export function saidAbove(page: SitePage | null, title: string): boolean {
  const pages = sectionOf(page)?.pages ?? [];
  const link = pages.length > 1 ? pages.find((p) => p.page === page)?.label : undefined;
  if (title === hereOf(page) || title === link) return true;
  return link !== undefined && title.toLowerCase().endsWith(` ${link.toLowerCase()}`);
}

/** The mark with our name, or with the section's on an upright phone, and the menu. */
function TopLine(props: { readonly page: SitePage | null; readonly extra: string }): JSX.Element {
  const here = hereOf(props.page);
  return (
    <header class={`ots-header${props.extra}`} data-here={here === null ? undefined : ""}>
      <p class="ots-logoline">
        <Brand />
        {here !== null && (
          <span class="ots-here" aria-hidden="true">
            {here}
          </span>
        )}
      </p>
      <SiteNav current={props.page} />
    </header>
  );
}

export const BLOCKED_STORAGE =
  "Your browser blocks saved data, so we'll forget your league when you close this page.";

/** The pages where forgetting matters. */
const REMEMBERS: readonly (SitePage | null)[] = ["league", "panel", "practice"];

/** The pages of the menu that explain themselves, each by the folder of its help. */
const HELP_OF: Partial<Record<SitePage, string>> = {
  panel: "dashboard",
  board: "board",
  practice: "practice",
  keepers: "keepers",
  scouting: "scouting",
  cheatsheet: "cheatsheet",
  stats: "stats",
  strategies: "strategies",
  rewind: "rewind",
  today: "today",
  "player-stats": "playerstats",
  injuries: "injuries",
  dynasty: "dynasty",
  account: "account",
  rookies: "rookies",
  "draft-order": "order",
  teams: "teams",
  scoring: "scoring",
  schedule: "schedule",
  rankings: "rankings",
  leaders: "leaders",
  trending: "trending",
  corrections: "corrections",
  career: "career",
  "next-season": "next-season",
  "playoff-pool": "playoff-pool",
  "nfl-playoffs": "nfl-playoffs",
  standings: "standings",
  "season-values": "season-values",
};

function helpOf(page: SitePage | null, given?: string): string | undefined {
  return given ?? (page === null ? undefined : HELP_OF[page]);
}

/** The title with the way back beside it, on a page that has one. */
function Backed(props: { readonly back: boolean; readonly children: ComponentChildren }) {
  if (!props.back) return <>{props.children}</>;
  return (
    <div class="ots-backed">
      <PageBack />
      {props.children}
    </div>
  );
}

export function PageHeader(props: {
  /** Which page this is (null: none, as on the account page). */
  readonly page: SitePage | null;
  /** The page's name when it is not one of the menu's pages ("Account"). */
  readonly title?: string;
  /** The page's own title in the `h1`; by default its name in the menu. `null`: the page
   * draws its own `PageTitle` (the League page, whose title follows its tab). */
  readonly heading?: string | null;
  /** The one line under the title. */
  readonly line?: string | undefined;
  /** Pages of the group to leave out of the row of links (Draft rewind, until a season is
   * ready to replay). The page you are on is never left out. */
  readonly hide?: readonly SitePage[];
  /** Stands under the group's row of links, in the same place on each of its pages. */
  readonly under?: ComponentChildren;
  /** The help of a page that isn't in the menu. */
  readonly help?: string;
  /** A page beside League: a way back above its title. */
  readonly back?: boolean;
  /** Extra classes (the cheat sheet hides the header when printing). */
  readonly class?: string;
}): JSX.Element {
  // Every page with a league has this header: signing out in another window loads it again.
  useEffect(() => watchLeaving(window, browserStore(), () => location.reload()), []);
  const section = sectionOf(props.page);
  const grouped = section !== null && section.pages.length > 1;
  const links = useLinks(section, props.page, props.hide);
  const named = ALL_PAGES.find((p) => p.page === props.page)?.label;
  const heading = props.heading === undefined ? (props.title ?? named ?? "") : props.heading;
  useHelp(helpOf(props.page, props.help));
  const extra = props.class === undefined ? "" : ` ${props.class}`;
  return (
    <>
      <TopLine page={props.page} extra={extra} />
      {storageBlocked() && REMEMBERS.includes(props.page) && (
        <p class={`ots-blocked${extra}`}>{BLOCKED_STORAGE}</p>
      )}
      {grouped && links !== undefined && (
        <nav class={`ots-pages${extra}`} aria-label={`${section.label} pages`}>
          {links.map((p) => (
            <a key={p.page} href={p.href} aria-current={p.page === props.page ? "page" : undefined}>
              {p.label}
            </a>
          ))}
        </nav>
      )}
      {props.under}
      <Backed back={props.back === true}>
        {heading !== null &&
          heading !== "" &&
          (TITLE_UNSEEN.includes(props.page) ? (
            <h1 class="ot-sr">{heading}</h1>
          ) : (
            <PageTitle line={props.line} said={saidAbove(props.page, heading)}>
              {heading}
            </PageTitle>
          ))}
      </Backed>
    </>
  );
}
