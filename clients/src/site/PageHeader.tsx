/**
 * The header every dashboard page starts with: the logo, OnTheClock, the page's name
 * and the site menu. One component so every page's header is the same size and shape.
 */
import type { JSX } from "preact";

import { Logo } from "../ui/common";
import { SiteNav, type SitePage } from "../ui/SiteNav";

export function PageHeader(props: {
  /** Which menu item is this page (null: none, as on the account page). */
  readonly page: SitePage | null;
  /** The page's name after "OnTheClock", in lower case ("keepers"). */
  readonly title: string;
  /** Extra classes (the cheat sheet hides the header when printing). */
  readonly class?: string;
}): JSX.Element {
  return (
    <header class={props.class === undefined ? "ots-header" : `ots-header ${props.class}`}>
      <h1>
        <Logo size={24} /> OnTheClock <span>{props.title}</span>
      </h1>
      <SiteNav current={props.page} />
    </header>
  );
}
