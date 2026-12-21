/**
 * The menu every dashboard page shares, so each page reaches every other one, in the
 * order a season goes: the draft and its prep tools, then the league during the
 * season, then how the advice is measured. Absolute paths: the pages are all served
 * under `/app/` on the server's own origin. On a phone the links wrap onto a second
 * row, so every page stays in view.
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
.ot-sitenav { display: flex; flex-wrap: wrap; gap: 2px; font-size: 14px; max-width: 100%; }
.ot-sitenav a { display: inline-flex; align-items: center; min-height: 40px; padding: 0 10px; border-radius: 8px; color: var(--ot-text-2, #cfd6df); text-decoration: none; font-weight: 500; white-space: nowrap; }
.ot-sitenav a:hover { color: var(--ot-text, #eef1f5); background: var(--ot-raised, #1d242d); }
.ot-sitenav a[aria-current="page"] { color: var(--ot-text, #eef1f5); background: var(--ot-raised, #1d242d); font-weight: 650; box-shadow: inset 0 -2px 0 var(--ot-accent, #ffb224); }
.ot-sitenav a:focus-visible { outline: 2px solid var(--ot-focus, #8ab8ff); outline-offset: -2px; }
@media (max-width: 720px) { .ots-header .ot-sitenav { flex-basis: 100%; margin: 0 -10px; } .ot-sitenav a { padding: 0 9px; } }
`;

/** The menu, with `current` marked as the page you are on (none on a page that is not
 * in it, such as the account page). */
export function SiteNav({ current }: { readonly current: SitePage | null }): JSX.Element {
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
