/** The plain-HTML pages' header and footer as the build writes them into the file. */
import { renderToString } from "preact-render-to-string";

import { SITE_NAV_CSS } from "../ui/SiteNav";
import { FRAME_CSS } from "./base";
import { ChromeFoot, ChromeHead, type ChromeName } from "./chrome";
import { TOKENS_CSS } from "./tokens";
import { WIDE_CSS } from "./wide";

/** Only the two frames around them: the page's own text keeps its own styles. Written into
 * the file here and never sent again with the script. */
const CHROME_CSS = `${TOKENS_CSS}
${FRAME_CSS}
${SITE_NAV_CSS}
${WIDE_CSS}
.ot-chrome { font: 400 var(--ot-text-base)/1.5 var(--ot-font); }
.ots-frame.ot-chrome-head { padding-bottom: 0; }
.ots-frame.ot-chrome-foot { padding-top: 0; padding-bottom: 0; gap: 0; }
@media print { .ot-chrome { display: none !important; } }
`;

export function draw(name: ChromeName): {
  readonly head: string;
  readonly foot: string;
  readonly css: string;
} {
  return {
    head: renderToString(<ChromeHead name={name} />),
    foot: renderToString(<ChromeFoot name={name} />),
    css: CHROME_CSS,
  };
}
