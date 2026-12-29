/**
 * "See also", at the foot of a page of its own: the two or three pages that go with it
 * (`related` in its `page.json`). It also notes the page as opened, for Everything's
 * "Opened lately".
 */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { ENTRIES } from "../everything/entries";
import { noteOpened } from "../everything/opened";
import { browserStore } from "./browser-store";
import { RELATED } from "./page-related-rows";
import { SIGNED_IN_NOTE } from "./signed-in-note";

const CSS = `
.ot-see { flex: 0 0 100%; grid-column: 1 / -1; width: 100%; display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: var(--ot-space-2); padding: var(--ot-space-3) 0; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.ot-see a { display: inline-flex; align-items: center; min-height: 40px; padding: 0 var(--ot-space-3); border: 1px solid var(--ot-line); border-radius: var(--ot-radius-md); color: var(--ot-text-2); text-decoration: none; }
.ot-see a:hover { color: var(--ot-text); border-color: var(--ot-line-strong); }
@media print { .ot-see { display: none; } }
`;

/** The pages `address` offers. The front page offers none to someone signed in. */
function offered(address: string): readonly { href: string; label: string }[] {
  if (address === "/app/" && browserStore()?.getItem(SIGNED_IN_NOTE)) return [];
  const related = RELATED.find(([href]) => href === address)?.[2] ?? [];
  return related.flatMap((href) => {
    const page = RELATED.find(([other]) => other === href);
    return page === undefined ? [] : [{ href, label: page[1] }];
  });
}

export function SeeAlso({ address }: { readonly address: string }): JSX.Element | null {
  const here = ENTRIES.find((e) => !e.league && e.href === address);
  useEffect(() => {
    // Not the front page: it is one tap away anyway, and a first visit there keeps nothing.
    if (here !== undefined && here.href !== "/app/") noteOpened(browserStore(), here.href);
  }, [here]);
  const others = offered(address);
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
