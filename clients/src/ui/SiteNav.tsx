/**
 * The menu every dashboard page shares, so each page reaches every other one: the
 * draft panel, practice drafts, the keeper calculator, the prep board, the league page, the dynasty trade values, the stats
 * page, the strategies page, the backup cheat sheet and the user guide. Absolute
 * paths: the pages are all served under `/app/` on the server's own origin.
 */
import type { JSX } from "preact";

export type SitePage =
  | "panel"
  | "practice"
  | "keepers"
  | "board"
  | "league"
  | "dynasty"
  | "stats"
  | "strategies"
  | "cheatsheet"
  | "guide";

export const SITE_PAGES: readonly {
  readonly page: SitePage;
  readonly href: string;
  readonly label: string;
}[] = [
  { page: "panel", href: "/app/", label: "Draft panel" },
  { page: "practice", href: "/app/practice/", label: "Practice" },
  { page: "keepers", href: "/app/keepers/", label: "Keepers" },
  { page: "board", href: "/app/board/", label: "Prep board" },
  { page: "league", href: "/app/league/", label: "League" },
  { page: "dynasty", href: "/app/dynasty/", label: "Dynasty trades" },
  { page: "stats", href: "/app/stats/", label: "Stats" },
  { page: "strategies", href: "/app/strategies/", label: "Strategies" },
  { page: "cheatsheet", href: "/app/cheatsheet/", label: "Cheat sheet" },
  { page: "guide", href: "/app/guide/", label: "Guide" },
];

/** The pages used most while drafting stay on the bar; the rest sit under "More". */
const PRIMARY: readonly SitePage[] = ["panel", "board", "league", "practice", "keepers"];

/** CSS for the menu; each page adds it to its own styles. */
export const SITE_NAV_CSS = `
.ot-sitenav { display: flex; flex-wrap: wrap; align-items: stretch; gap: 0 2px; font-size: 14px; }
.ot-sitenav a, .ot-more summary { display: inline-flex; align-items: center; min-height: 44px; padding: 0 12px; color: #a7b1bf; text-decoration: none; box-shadow: inset 0 -2px 0 transparent; cursor: pointer; list-style: none; }
.ot-more summary::-webkit-details-marker { display: none; }
.ot-sitenav a:hover, .ot-more summary:hover { color: #f4f6f9; }
.ot-sitenav a[aria-current="page"], .ot-more[data-current] summary { color: #f4f6f9; font-weight: 600; box-shadow: inset 0 -2px 0 #ffb224; }
.ot-sitenav a:focus-visible, .ot-more summary:focus-visible { outline: 2px solid #8ab8ff; outline-offset: -2px; }
.ot-more { position: relative; }
.ot-more summary::after { content: ""; margin-left: 7px; border: 4px solid transparent; border-top-color: currentColor; border-bottom: 0; }
.ot-more-list { position: absolute; right: 0; top: 100%; z-index: 20; display: flex; flex-direction: column; min-width: 180px; padding: 6px; border-radius: 8px; background: #1b222b; border: 1px solid #3a4452; box-shadow: 0 8px 24px rgba(0,0,0,.5); }
.ot-more-list a { border-radius: 4px; box-shadow: none; min-height: 40px; }
.ot-more-list a:hover { background: #232b36; }
.ot-more-list a[aria-current="page"] { box-shadow: none; color: #ffb224; }
`;

/** The menu, with `current` marked as the page you are on. */
export function SiteNav({ current }: { readonly current: SitePage }): JSX.Element {
  const link = (item: (typeof SITE_PAGES)[number]): JSX.Element => (
    <a key={item.page} href={item.href} aria-current={item.page === current ? "page" : undefined}>
      {item.label}
    </a>
  );
  const main = SITE_PAGES.filter((i) => PRIMARY.includes(i.page));
  const more = SITE_PAGES.filter((i) => !PRIMARY.includes(i.page));
  const inMore = more.some((i) => i.page === current);
  return (
    <nav class="ot-sitenav" aria-label="OnTheClock pages">
      {main.map(link)}
      <details class="ot-more" data-current={inMore ? "" : undefined}>
        <summary>More</summary>
        <div class="ot-more-list">{more.map(link)}</div>
      </details>
    </nav>
  );
}
