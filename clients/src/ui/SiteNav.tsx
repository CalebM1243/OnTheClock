/**
 * The menu every dashboard page shares, so each page reaches every other one: the
 * draft panel, practice drafts, the keeper calculator, the prep board, the league page, the scouting report, the dynasty trade values, the stats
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
  | "scouting"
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
  { page: "scouting", href: "/app/scouting/", label: "Scouting" },
  { page: "dynasty", href: "/app/dynasty/", label: "Dynasty trades" },
  { page: "stats", href: "/app/stats/", label: "Stats" },
  { page: "strategies", href: "/app/strategies/", label: "Strategies" },
  { page: "cheatsheet", href: "/app/cheatsheet/", label: "Cheat sheet" },
  { page: "guide", href: "/app/guide/", label: "Guide" },
];

/** CSS for the menu; each page adds it to its own styles. */
export const SITE_NAV_CSS = `
.ot-sitenav { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 14px; }
.ot-sitenav a { display: inline-flex; align-items: center; min-height: 44px; color: #8ab8ff; text-decoration: none; }
.ot-sitenav a:hover { text-decoration: underline; }
.ot-sitenav a[aria-current="page"] { color: #eef1f5; font-weight: 600; text-decoration: none; }
.ot-sitenav a:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
`;

/** The menu, with `current` marked as the page you are on. */
export function SiteNav({ current }: { readonly current: SitePage }): JSX.Element {
  return (
    <nav class="ot-sitenav" aria-label="OnTheClock pages">
      {SITE_PAGES.map((item) => (
        <a
          key={item.page}
          href={item.href}
          aria-current={item.page === current ? "page" : undefined}
        >
          {item.label}
        </a>
      ))}
    </nav>
  );
}
