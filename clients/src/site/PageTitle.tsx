/** The page's name: the one `h1` of every dashboard page, with at most one line of text
 * under it. The logo line in the header is not a heading. */
import type { ComponentChildren, JSX } from "preact";

import { HelpButton } from "./help-button";

export function PageTitle(props: {
  readonly children: string;
  /** At most one line. Longer explanations go in a fold at the end of the page. */
  readonly line?: string | undefined;
  /** An id for the heading, for the code that moves focus to it after a jump. */
  readonly id?: string | undefined;
  /** The header or the row of links says this very name just above. An upright phone then
   * doesn't draw it again (ui/SiteNav.tsx); it is still the page's heading. */
  readonly said?: boolean | undefined;
  /** The page's help (site/PageHelp.tsx): a question mark beside the title opens it. */
  readonly help?: string | undefined;
}): JSX.Element {
  return (
    <div class="ots-title" data-said={props.said === true ? "" : undefined}>
      <h1
        id={props.id}
        {...(props.id === undefined ? {} : { tabIndex: -1, "data-page-heading": "" })}
      >
        {props.children}
      </h1>
      {props.help !== undefined && <HelpButton help={props.help} />}
      {props.line !== undefined && <p>{props.line}</p>}
    </div>
  );
}

/** Three player rows drawn in outline, over the words that say what to do. */
export function EmptyState(props: { readonly children: ComponentChildren }): JSX.Element {
  return (
    <div class="ots-empty">
      <span class="ots-empty-art" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      {props.children}
    </div>
  );
}
