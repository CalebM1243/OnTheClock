/** One headline (#3107): its title, which opens the story on its own site in a new tab, and
 * under it the site and how long ago. The title is a stranger's text: plain text only. */
import type { ComponentChildren, JSX } from "preact";

import type { HeadlineOut } from "../core/api.gen";
import { agoWords } from "../player/latest";

export const HEADLINE_CSS = `
.ot-head { display: block; min-width: 0; }
.ot-head a { display: inline-block; padding: 5px 0; color: var(--ot-text); font-weight: 600; line-height: 1.35; text-decoration: none; }
.ot-head a > span { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
/* A finger gets 44 px on one line too; the room comes out of the words around it. */
@media (pointer: coarse) { .ot-head a { padding: 12px 0; margin: -7px 0; } }
@media (hover: hover) { .ot-head a:hover { text-decoration: underline; text-underline-offset: 3px; } }
.ot-head small { display: block; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ot-head-from { color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ot-head-more { align-self: flex-start; min-height: var(--ot-control); padding: 0; border: 0; background: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); font-weight: 600; text-align: left; cursor: pointer; }
`;

export function Headline(props: {
  readonly headline: HeadlineOut;
  readonly now: number;
  /** Said before the site. */
  readonly children?: ComponentChildren;
}): JSX.Element {
  const { headline, now } = props;
  const ago = agoWords(headline.time, now);
  return (
    <span class="ot-head">
      <a href={headline.url} target="_blank" rel="noopener noreferrer">
        <span>{headline.title}</span>
      </a>
      <small>
        {props.children}
        {headline.site}
        {ago !== null && ` · ${ago}`}
      </small>
    </span>
  );
}

/** Who finds them: GDELT asks to be named with a link wherever its lists are used. */
export function FoundBy(): JSX.Element {
  return (
    <span class="ot-head-from">
      Headlines found by the{" "}
      <a
        class="ots-asked"
        href="https://www.gdeltproject.org/"
        target="_blank"
        rel="noopener noreferrer"
      >
        GDELT Project
      </a>
    </span>
  );
}
