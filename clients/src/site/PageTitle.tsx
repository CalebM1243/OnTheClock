/** What a page is and what it does for you: the first thing under the menu. And the drawn
 * placeholder a list or result shows while it has nothing to show yet. */
import type { ComponentChildren, JSX } from "preact";

export function PageTitle(props: {
  readonly title: string;
  readonly children?: ComponentChildren;
}): JSX.Element {
  return (
    <div class="ots-title">
      <h2>{props.title}</h2>
      {props.children !== undefined && <p>{props.children}</p>}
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

/** Grey shapes of what is coming, over the sentence that says what is loading. */
export function LoadingShapes(props: { readonly children: ComponentChildren }): JSX.Element {
  return (
    <div class="ots-loading">
      <span class="ots-skel" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      <p role="status">{props.children}</p>
    </div>
  );
}
