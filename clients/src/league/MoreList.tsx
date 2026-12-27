/** The "More" page: the League pages that are not about this week, in two groups, each
 * with your own headline where this device has one (more-facts.ts) and else the question
 * it answers. A list in the page, not a pop-up. */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { Icon } from "../site/Icon";
import { loadMorePages } from "./more-loader";
import { dynastyLeague, knownNoMoves, usePlay } from "./kind";
import { splitLine, useLinesNow } from "./more-facts";
import { moreRows, type MoreGroup } from "./tabs";
import type { TabProps } from "./types";

type MoreItem = MoreGroup["items"][number];

export const MORE_ID = "more";
/** The id of the page title while More is open: the list is named by it. */
export const MORE_TITLE_ID = "otl-more-title";

/** Yahoo is switched off and has no weeks ahead to read, so no row. */
const shownOn = (
  platform: TabProps["platform"],
  items: readonly MoreItem[],
): readonly MoreItem[] =>
  platform === "yahoo" ? items.filter((item) => item.page !== "weeks") : items;

export function MoreList(
  props: Parameters<typeof usePlay>[0] &
    Pick<TabProps, "now"> & { readonly onPick: (id: string) => void },
): JSX.Element {
  const lines = useLinesNow(props);
  const play = usePlay(props);
  const dynasty = dynastyLeague(props);
  // Fetched while the person reads the list; a failure is said when a page is opened.
  useEffect(() => {
    loadMorePages().catch(() => undefined);
  }, []);
  return (
    <section class="ots-card otl-menu" aria-labelledby={MORE_TITLE_ID}>
      {moreRows(play, dynasty, knownNoMoves(props)).map((group) => (
        <div key={group.title} class="otl-menu-group">
          <h2>{group.title}</h2>
          <ul>
            {shownOn(props.platform, group.items).map(({ tab, page, about, icon }) => (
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
                  <MenuWords
                    id={`otl-about-${tab.id}`}
                    label={tab.label}
                    about={about}
                    line={lines[page]}
                  />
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

/** A page's name with what it is about or, where this device has it, your own headline:
 * its figure is the largest thing of the row. */
function MenuWords(props: {
  readonly id: string;
  readonly label: string;
  readonly about: string;
  readonly line: string | null | undefined;
}): JSX.Element {
  const { id, label, about, line } = props;
  const parts = line ? splitLine(line) : null;
  if (parts === null) {
    return (
      <span class="otl-menu-text">
        <strong>{label}</strong>
        <span id={id} class={line ? "otl-menu-yours" : undefined}>
          {line ?? about}
        </span>
      </span>
    );
  }
  return (
    <>
      <span class="otl-menu-text">
        <strong>{label}</strong>
        <span id={id} class="otl-sr">
          {line}
        </span>
        {parts.words !== "" && <span aria-hidden="true">{parts.words}</span>}
      </span>
      <span class="otl-menu-figure" aria-hidden="true">
        {parts.figure}
      </span>
    </>
  );
}
