/**
 * The header every dashboard page starts with: the logo, OnTheClock, the page's name
 * and the site menu. One component so every page's header is the same size and shape.
 * A page of a group (Prep, Results) is named by its group, and a row of links to the
 * group's pages sits under the header with the page you are on marked: the pages stay
 * separate, each at its own address.
 */
import type { JSX } from "preact";

import { Logo } from "../ui/common";
import { SiteNav, sectionOf, type SitePage } from "../ui/SiteNav";

export function PageHeader(props: {
  /** Which page this is (null: none, as on the account page). */
  readonly page: SitePage | null;
  /** The page's name after "OnTheClock", in lower case ("account"). Not needed for a page
   * of a group: the group's name is used. */
  readonly title?: string;
  /** Pages of the group to leave out of the row of links (Draft rewind, until a season is
   * ready to replay). The page you are on is never left out. */
  readonly hide?: readonly SitePage[];
  /** Extra classes (the cheat sheet hides the header when printing). */
  readonly class?: string;
}): JSX.Element {
  const section = sectionOf(props.page);
  const grouped = section !== null && section.pages.length > 1;
  const links = section?.pages.filter(
    (p) => p.page === props.page || !(props.hide ?? []).includes(p.page),
  );
  const title = grouped ? section.label.toLowerCase() : (props.title ?? "");
  const extra = props.class === undefined ? "" : ` ${props.class}`;
  return (
    <>
      <header class={`ots-header${extra}`}>
        <h1>
          <Logo size={24} /> <b class="ots-brand">OnTheClock</b> <span>{title}</span>
        </h1>
        <SiteNav current={props.page} />
      </header>
      {grouped && links !== undefined && (
        <nav class={`ots-pages${extra}`} aria-label={`${section.label} pages`}>
          {links.map((p) => (
            <a key={p.page} href={p.href} aria-current={p.page === props.page ? "page" : undefined}>
              {p.label}
            </a>
          ))}
        </nav>
      )}
    </>
  );
}
