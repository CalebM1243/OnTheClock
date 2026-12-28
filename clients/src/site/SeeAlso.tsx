/**
 * "See also", at the foot of a page of its own: up to three pages of its group on
 * Everything. It also notes the page as opened, for Everything's "Opened lately".
 */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { ENTRIES } from "../everything/entries";
import { noteOpened } from "../everything/opened";
import { browserStore } from "./browser-store";

const CSS = `
.ot-see { grid-column: 1 / -1; width: 100%; display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-3) 0; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.ot-see a { display: inline-flex; align-items: center; min-height: 40px; padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); color: var(--ot-text-2); text-decoration: none; }
.ot-see a:hover { color: var(--ot-text); border-color: var(--ot-line-strong); }
@media print { .ot-see { display: none; } }
`;

export function SeeAlso({ address }: { readonly address: string }): JSX.Element | null {
  const here = ENTRIES.find((e) => !e.league && e.href === address);
  useEffect(() => {
    // Not the front page: it is one tap away anyway, and a first visit there keeps nothing.
    if (here !== undefined && here.href !== "/app/") noteOpened(browserStore(), here.href);
  }, [here]);
  if (here === undefined) return null;
  const others = ENTRIES.filter((e) => e.group === here.group && e !== here).slice(0, 3);
  if (others.length === 0) return null;
  return (
    <nav class="ot-see" aria-label="See also">
      <style>{CSS}</style>
      <span>See also</span>
      {others.map((e) => (
        <a key={e.href} href={e.href}>
          {e.label}
        </a>
      ))}
    </nav>
  );
}
