/** The mark and the name together, in the headline font, with the name's capitals about as
 * tall as the mark (#1511). The name has a fixed width (3.3em is "Handcuff" in Barlow
 * Condensed 700, and the stand-in face is a little narrower), so nothing moves when the
 * headline font arrives. The guide, privacy and terms pages get it from here
 * too (site/chrome.tsx). */
import type { JSX } from "preact";

import { Logo } from "../ui/common";

export const BRAND_CSS = `
.ot-brand { display: inline-flex; align-items: center; gap: 8px; }
.ot-brand svg { flex: none; color: var(--ot-accent-mark); }
.ot-brand-name { width: 3.3em; white-space: nowrap; font: 700 min(var(--ot-text-title), 12vw)/1 var(--ot-font-head); color: var(--ot-text); }
.ot-brand[data-at="foot"] .ot-brand-name { font-size: var(--ot-text-xl); }
.ot-brand[data-at="front"] .ot-brand-name { font-size: min(var(--ot-text-display), 12vw); }
`;

/** The mark's size in a page's header at the top of the front page and in the footer. */
const MARK = { header: 24, front: 36, foot: 20 } as const;

export function Brand(props: { readonly at?: keyof typeof MARK }): JSX.Element {
  const at = props.at ?? "header";
  return (
    <span class="ot-brand" data-at={at}>
      <Logo size={MARK[at]} />
      <b class="ot-brand-name">Handcuff</b>
    </span>
  );
}
