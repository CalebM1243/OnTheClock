/**
 * The header every dashboard page starts with: the logo, Handcuff and the site menu,
 * then the page's title (`PageTitle`, the page's one `h1`). One component so every page's
 * header is the same size and shape.
 * A page of a group (Prep, Results) is named by its group, and a row of links to the
 * group's pages sits between the header and the title, in the same place on every page, with the page you are on marked: the pages stay
 * separate, each at its own address.
 */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { Logo } from "../ui/common";
import { PageTitle } from "./PageTitle";
import { browserStore, storageBlocked } from "./browser-store";
import { watchLeaving } from "./left-elsewhere";
import { ALL_PAGES, SiteNav, sectionOf, type SitePage } from "../ui/SiteNav";

/** The tier list and the cheat sheet have their `h1` for screen readers only: the players
 * stay within the first screen, and the cheat sheet's setup names itself. */
const TITLE_UNSEEN: readonly (SitePage | null)[] = ["board", "cheatsheet"];

export const BLOCKED_STORAGE =
  "Your browser blocks saved data, so we'll forget your league when you close this page.";

/** The pages where forgetting matters. */
const REMEMBERS: readonly (SitePage | null)[] = ["league", "panel", "practice"];

export function PageHeader(props: {
  /** Which page this is (null: none, as on the account page). */
  readonly page: SitePage | null;
  /** The page's name when it is not one of the menu's pages ("Account"). */
  readonly title?: string;
  /** The page's own title in the `h1`; by default its name in the menu. `null`: the page
   * draws its own `PageTitle` (the League page, whose title follows its tab). */
  readonly heading?: string | null;
  /** The one line under the title. */
  readonly line?: string;
  /** Pages of the group to leave out of the row of links (Draft rewind, until a season is
   * ready to replay). The page you are on is never left out. */
  readonly hide?: readonly SitePage[];
  /** Extra classes (the cheat sheet hides the header when printing). */
  readonly class?: string;
}): JSX.Element {
  // Every page with a league has this header: signing out in another window loads it again.
  useEffect(() => watchLeaving(window, browserStore(), () => location.reload()), []);
  const section = sectionOf(props.page);
  const grouped = section !== null && section.pages.length > 1;
  const links = section?.pages.filter(
    (p) => p.page === props.page || !(props.hide ?? []).includes(p.page),
  );
  const named = ALL_PAGES.find((p) => p.page === props.page)?.label;
  const heading = props.heading === undefined ? (props.title ?? named ?? "") : props.heading;
  const extra = props.class === undefined ? "" : ` ${props.class}`;
  return (
    <>
      <header class={`ots-header${extra}`}>
        <p class="ots-logoline">
          <Logo size={24} /> <b class="ots-brand">Handcuff</b>
        </p>
        <SiteNav current={props.page} />
      </header>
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
      {heading !== null &&
        heading !== "" &&
        (TITLE_UNSEEN.includes(props.page) ? (
          <h1 class="ot-sr">{heading}</h1>
        ) : (
          <PageTitle line={props.line}>{heading}</PageTitle>
        ))}
    </>
  );
}
