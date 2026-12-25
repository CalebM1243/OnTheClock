/** The mark and the name together, in the headline font, with the name's capitals about as
 * tall as the mark (#1511). The name has a fixed width (3.3em is "Handcuff" in Barlow
 * Condensed 700, and the stand-in face is a little narrower), so nothing moves when the
 * headline font arrives. The guide, privacy and terms pages run no script and copy it by
 * hand. */
import type { JSX } from "preact";

import { Logo } from "../ui/common";

export const BRAND_CSS = `
.ot-brand { display: inline-flex; align-items: center; gap: 8px; }
.ot-brand svg { flex: none; color: var(--ot-accent-mark); }
.ot-brand-name { width: 3.3em; white-space: nowrap; font: 700 min(var(--ot-text-title), 12vw)/1 var(--ot-font-head); color: var(--ot-text); }
`;

export function Brand(): JSX.Element {
  return (
    <span class="ot-brand">
      <Logo size={24} />
      <b class="ot-brand-name">Handcuff</b>
    </span>
  );
}
