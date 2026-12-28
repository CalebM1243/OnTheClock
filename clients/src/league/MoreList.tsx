/** The "More" page: the League pages that are not about this week, in two groups, each
 * with your own headline where this device has one (more-facts.ts) and else the question
 * it answers. A list in the page, not a pop-up. */
import type { JSX } from "preact";
import { useContext, useEffect } from "preact/hooks";

import { Icon } from "../site/Icon";
import { OnlyPages } from "./limit";
import { loadMorePage } from "./more-loader";
import { dynastyLeague, knownNoMoves, usePlay } from "./kind";
import { ONE_SEASON, splitLine, useFirstLines, useLinesNow } from "./more-facts";
import { OFF_SEASON } from "./off-season";
import { FIRST_TAB, moreRows, type MoreGroup } from "./tabs";
import type { TabProps } from "./types";

type MoreItem = MoreGroup["items"][number];

export const MORE_ID = "more";
/** The id of the page title while More is open: the list is named by it. */
export const MORE_TITLE_ID = "otl-more-title";

/** Yahoo is switched off and has no weeks ahead or rules to read, so no rows. Only Sleeper
 * sends other teams' claims. */
const shownOn = (platform: TabProps["platform"], items: readonly MoreItem[]): readonly MoreItem[] =>
  items.filter(
    (item) =>
      (platform !== "yahoo" ||
        !["weeks", "rules", "built", "hurt", "prizes"].includes(item.page)) &&
      (platform === "sleeper" || item.page !== "claims"),
  );

/** The rows of a page that has only some of them; a heading left with none goes. */
function onlyPages(groups: readonly MoreGroup[], only: ReadonlySet<string> | null) {
  if (only === null) return groups;
  return groups
    .map((group) => ({ ...group, items: group.items.filter(({ page }) => only.has(page)) }))
    .filter((group) => group.items.length > 0);
}

export function MoreList(
  props: Parameters<typeof usePlay>[0] &
    Pick<TabProps, "now" | "firstTab"> & { readonly onPick: (id: string) => void },
): JSX.Element {
  const lines = useLinesNow(props);
  const play = usePlay(props);
  const dynasty = dynastyLeague(props);
  const only = useContext(OnlyPages);
  const rows = onlyPages(moreRows(play, dynasty, knownNoMoves(props)), only);
  const fromCard = rows.some((group) =>
    group.items.some(({ page }) => page === "standings" || page === "luck" || page === "regret"),
  );
  // Off the season, or before the draft, the first tab is called something else.
  const playing = props.firstTab === undefined || props.firstTab === FIRST_TAB.label;
  const read = useFirstLines(props, play !== null && playing && fromCard);
  // While the person reads the list: what every page here shares, and the one script behind
  // Standings and seven more of the pages (MovesPanel), so those open at once. The other
  // pages' code waits until theirs is opened.
  useEffect(() => {
    loadMorePage("standings").catch(() => undefined);
  }, []);
  // Fetched as a finger or the keyboard lands on a row, a moment before the tap ends; a
  // failure is said when the page is opened.
  const soon = (page: MoreItem["page"]): void => void loadMorePage(page).catch(() => undefined);
  return (
    <section class="ots-card otl-menu" aria-labelledby={MORE_TITLE_ID}>
      {rows.map((group) => (
        <div key={group.title} class="otl-menu-group">
          <h2>{group.title}</h2>
          <ul>
            {shownOn(props.platform, group.items)
              .filter(({ page }) => page !== "history" || lines.history !== ONE_SEASON)
              // Nothing is left to come once the season is known to be over (issue #2500).
              .filter(({ page }) => page !== "weeks" || props.firstTab !== OFF_SEASON)
              .map(({ tab, page, about, icon }) => (
                <li key={tab.id}>
                  <button
                    type="button"
                    aria-label={tab.label}
                    aria-describedby={`otl-about-${tab.id}`}
                    onClick={() => props.onPick(tab.id)}
                    onPointerDown={() => soon(page)}
                    onFocus={() => soon(page)}
                  >
                    <span class="otl-menu-tile">
                      <Icon name={icon} size={22} />
                    </span>
                    <MenuWords
                      id={`otl-about-${tab.id}`}
                      label={tab.label}
                      about={about}
                      line={lines[page]}
                      fresh={read}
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
      <a class="otl-menu-all" href="/app/all/">
        Everything in Handcuff
      </a>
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
  /** The headlines have just been read: the figure fades in. */
  readonly fresh: boolean;
}): JSX.Element {
  const { id, label, about, line, fresh } = props;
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
      <span class={`otl-menu-figure${fresh ? " otl-menu-new" : ""}`} aria-hidden="true">
        {parts.figure}
      </span>
    </>
  );
}
