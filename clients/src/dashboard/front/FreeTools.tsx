/**
 * The pages that answer without an account, right under the front page's first screen: one
 * card each. Strategies and the results join where the server says they are open.
 */
import type { JSX } from "preact";

import type { AccountProbe } from "../../site/account-probe";

export interface FreeTool {
  /** The page's address under /app/. */
  readonly href: string;
  readonly title: string;
  readonly text: string;
  /** The line icon's path, in a 24 by 24 box. */
  readonly icon: string;
  /** Only where the server opens the results to everyone (`statsPublic`). */
  readonly results?: true;
}

const PEOPLE =
  "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM3 20a6 6 0 0 1 12 0M16 5.5a3 3 0 0 1 0 5.5M17 14a6 6 0 0 1 4 6";

export const FREE_TOOLS_TITLE = "Free, no account needed";

export const FREE_TOOLS: readonly FreeTool[] = [
  {
    href: "host/",
    title: "Host a draft",
    text: "Type the picks in and show the draft board on your TV.",
    icon: "M4 5h16v11H4zM9 20h6M12 16v4",
  },
  {
    href: "draft-order/",
    title: "Draft order",
    text: "Draw your league's draft order in front of everyone.",
    icon: "M10 6h11M10 12h11M10 18h11M3 5l2-1v5M3 15h3l-3 4h3",
  },
  {
    href: "team-names/",
    title: "Team names",
    text: "Names from your own players or a theme. Tap one to copy it.",
    icon: "M3 12V3h9l9 9-9 9-9-9ZM8 8h.01",
  },
  {
    href: "guillotine/",
    title: "Guillotine calculator",
    text: "Type a few projections and see your chance of scoring lowest.",
    icon: "M6 3h12M12 3v9M8 12h8l-4 8z",
  },
  {
    href: "handcuffs/",
    title: "Handcuffs",
    text: "Should you hold your running back's backup? Every team's, listed.",
    icon: PEOPLE,
  },
  {
    href: "strategies/",
    title: "Strategies",
    text: "Zero RB, Hero RB and more, tested on real drafts.",
    icon: "M3 17l6-6 4 4 8-8M15 7h6v6",
    results: true,
  },
  {
    href: "stats/",
    title: "How it did",
    text: "The advice in replays of past drafts, and how we tested it.",
    icon: "M4 20V10M10 20V4M16 20v-7M22 20H2",
    results: true,
  },
];

export function FreeTools(props: { readonly account: AccountProbe | null }): JSX.Element {
  const results = props.account?.statsPublic === true;
  return (
    <section class="otf-tools" aria-labelledby="otf-tools-h">
      <h2 id="otf-tools-h">{FREE_TOOLS_TITLE}</h2>
      <ul>
        {FREE_TOOLS.filter((tool) => tool.results !== true || results).map((tool) => (
          <li key={tool.href}>
            <a href={tool.href}>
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
                <path d={tool.icon} />
              </svg>
              <strong>{tool.title}</strong>
              <span>{tool.text}</span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

export const FREE_TOOLS_CSS = `
.otf-tools h2 { margin: 8px 0 12px; font: 700 var(--ot-text-title)/1 var(--ot-font-head); }
.otf .otf-tools ul { padding: 0; list-style: none; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.otf-tools li { display: flex; }
.otf-tools li:last-child:nth-child(odd) { grid-column: 1 / -1; }
.otf-tools a { flex: 1; min-height: 44px; display: flex; flex-direction: column; gap: 6px; padding: 14px; border-radius: var(--ot-radius-lg); background: var(--ot-surface); color: var(--ot-text-2); text-decoration: none; font-size: var(--ot-text-sm); box-sizing: border-box; }
.otf-tools strong { color: var(--ot-text); font-size: var(--ot-text-base); }
@media (min-width: 900px) { .otf-tools li:last-child:nth-child(odd) { grid-column: auto; } .otf .otf-tools ul { grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 16px; } }
`;
