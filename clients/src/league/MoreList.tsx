/** The "More" page: the League pages that are not about this week, in two groups, each
 * with the question it answers. A list in the page, not a pop-up. */
import type { JSX } from "preact";

import { MORE_GROUPS } from "./tabs";

export const MORE_ID = "more";

export function MoreList(props: { readonly onPick: (id: string) => void }): JSX.Element {
  return (
    <section class="ots-card otl-menu" aria-labelledby="otl-more-title">
      <h2 id="otl-more-title" data-page-heading>
        More
      </h2>
      {MORE_GROUPS.map((group) => (
        <div key={group.title} class="otl-menu-group">
          <h3>{group.title}</h3>
          <ul>
            {group.items.map(({ tab, about }) => (
              <li key={tab.id}>
                <button
                  type="button"
                  aria-label={tab.label}
                  aria-describedby={`otl-about-${tab.id}`}
                  onClick={() => props.onPick(tab.id)}
                >
                  <strong>{tab.label}</strong>
                  <span id={`otl-about-${tab.id}`}>{about}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

/** The way back from a page opened under More. */
export function BackToMore(props: { readonly onBack: () => void }): JSX.Element {
  return (
    <button type="button" class="ot-btn otl-back" onClick={props.onBack}>
      ‹ More
    </button>
  );
}
