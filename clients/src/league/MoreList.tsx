/** The "More" page: the League pages that are not about this week, in two groups, each
 * with the question it answers. A list in the page, not a pop-up. */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { Icon } from "../site/Icon";
import { loadMorePages } from "./more-loader";
import { dynastyLeague, useGuillotine } from "./kind";
import { moreRows } from "./tabs";

export const MORE_ID = "more";
/** The id of the page title while More is open: the list is named by it. */
export const MORE_TITLE_ID = "otl-more-title";

export function MoreList(
  props: Parameters<typeof useGuillotine>[0] & { readonly onPick: (id: string) => void },
): JSX.Element {
  const guillotine = useGuillotine(props);
  const dynasty = dynastyLeague(props);
  // Fetched while the person reads the list; a failure is said when a page is opened.
  useEffect(() => {
    loadMorePages().catch(() => undefined);
  }, []);
  return (
    <section class="ots-card otl-menu" aria-labelledby={MORE_TITLE_ID}>
      {moreRows(guillotine, dynasty).map((group) => (
        <div key={group.title} class="otl-menu-group">
          <h2>{group.title}</h2>
          <ul>
            {group.items.map(({ tab, about, icon }) => (
              <li key={tab.id}>
                <button
                  type="button"
                  aria-label={tab.label}
                  aria-describedby={`otl-about-${tab.id}`}
                  onClick={() => props.onPick(tab.id)}
                >
                  <span class="otl-menu-tile">
                    <Icon name={icon} size={22} />
                  </span>
                  <span class="otl-menu-text">
                    <strong>{tab.label}</strong>
                    <span id={`otl-about-${tab.id}`}>{about}</span>
                  </span>
                  <span class="otl-menu-go">
                    <Icon name="chevron-right" />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}
