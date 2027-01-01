/** The "More" page: the League pages that are not about this week (issue #2536), and the
 * player and NFL pages beside League that fit the time of year. What
 * matters now stands on top as full rows, then the pages you pinned, then the rest as tiles
 * in groups (more-layout.ts), with a field that filters as you type. Each page stands once,
 * with your own headline where this device has one (more-facts.ts). A list in the page, not
 * a pop-up. */
import type { JSX } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import { Icon, type IconName } from "../site/Icon";
import { usePins, type Pins } from "../site/pinned";
import { OnlyPages } from "./limit";
import { loadMorePage } from "./more-loader";
import { dynastyLeague, knownNoMoves, knownPlay, usePlay } from "./kind";
import { ONE_SEASON, splitLine, useFirstLines, useLinesNow, type Lines } from "./more-facts";
import { useDatesLine } from "./season-line";
import {
  BESIDE_SECTION,
  BESIDE_SHOWN,
  besidePages,
  nowPages,
  PLAYERS_HREF,
  SECTION_OF,
  SECTIONS,
  underPlayers,
} from "./more-layout";
import { pressProps, TileGroup, type MoreEntry, type TileActions } from "./MoreTiles";
import { OFF_SEASON } from "./off-season";
import { WILL_SHOW } from "../site/league-before-rows";
import { FIRST_TAB, MAIN_TABS, moreRows, type MoreGroup } from "./tabs";
import type { TabProps } from "./types";

type LeagueItem = MoreGroup["items"][number];
/** A row of the list: a page of League's, or one beside it. */
type MoreItem = Omit<LeagueItem, "tab"> & {
  readonly tab: Pick<LeagueItem["tab"], "id" | "label">;
};

export const MORE_ID = "more";
/** The id of the page title while More is open: the list is named by it. */
export const MORE_TITLE_ID = "otl-more-title";

/** Yahoo is switched off and has nothing for some pages to read, so no rows. Only Sleeper
 * sends other teams' claims (each page's `on`, pages/<page>.json). */
const shownOn = (platform: TabProps["platform"], items: readonly MoreItem[]): readonly MoreItem[] =>
  items.filter(
    (item) =>
      item.on === "all" ||
      (item.on === "not-yahoo" && platform !== "yahoo") ||
      platform === "sleeper",
  );

/** The rows of a page that has only some of them; a heading left with none goes. */
function onlyPages(groups: readonly MoreGroup[], only: ReadonlySet<string> | null) {
  if (only === null) return groups;
  return groups
    .map((group) => ({ ...group, items: group.items.filter(({ page }) => only.has(page)) }))
    .filter((group) => group.items.length > 0);
}

type Props = Parameters<typeof usePlay>[0] &
  Pick<TabProps, "now" | "firstTab" | "tabRow"> & { readonly onPick: (id: string) => void };

/** The pages this league has, in the order the tabs name them, each once. */
function useItems(props: Omit<Props, "onPick">, lines: Lines, play: ReturnType<typeof usePlay>) {
  const only = useContext(OnlyPages);
  const rows = onlyPages(moreRows(play, dynastyLeague(props), knownNoMoves(props)), only);
  return rows.flatMap((group) =>
    shownOn(props.platform, group.items)
      .filter(({ page }) => page !== "history" || lines.history !== ONE_SEASON)
      // Nothing is left to come once the season is known to be over (issue #2500).
      .filter(({ page }) => page !== "weeks" || props.firstTab !== OFF_SEASON)
      // What is a tab now isn't under More as well (issue #3175).
      .filter(({ tab }) => props.tabRow?.includes(tab.id) !== true),
  );
}

/** The ids of the pages this league has under More, tabs or not, and what is known of its
 * seasons. */
export function usePageIds(props: Omit<Props, "onPick" | "tabRow">): {
  readonly pages: readonly string[];
  readonly seasons: string | null | undefined;
} {
  const lines = useLinesNow(props);
  const items = useItems(props, lines, knownPlay(props) ?? "usual");
  return { pages: items.map(({ tab }) => tab.id), seasons: lines.history };
}

/** The League pages "See also" may name: those More lists for this league, and the tabs.
 * Before the draft a page that would only say what it will show is left out, and so are the
 * tabs after the first. `waiting`: the league hasn't drafted. */
export function useLeagueLabels(
  props: Omit<Props, "onPick">,
  waiting: boolean,
): (id: string) => string | null {
  const lines = useLinesNow(props);
  // A page is never left out on a guess: a league not yet known counts as a usual one.
  const { tabRow, ...rest } = props;
  const items = useItems(rest, lines, knownPlay(props) ?? "usual");
  const pages = [
    ...MAIN_TABS.filter((tab) => tabRow?.includes(tab.id) !== false).map((tab) => ({
      tab,
      soon: tab !== MAIN_TABS[0],
    })),
    ...items.map(({ tab, page }) => ({ tab, soon: page in WILL_SHOW })),
  ];
  return (id) =>
    pages.find((page) => page.tab.id === id && !(waiting && page.soon))?.tab.label ?? null;
}

/** A page beside League: its id is its address. */
const isBeside = (id: string): boolean => id.startsWith("/app/");

/** The address a page is pinned by, the same as Everything's. */
const hrefOf = (id: string): string => (isBeside(id) ? id : `/app/league/#${id}`);

/** The pages beside League as rows of this list; none where only some pages open (the sample
 * league). */
function useBeside(props: Props, pinned: readonly string[]): readonly MoreItem[] {
  const only = useContext(OnlyPages);
  if (only !== null) return [];
  return besidePages(props.now(), props.firstTab === OFF_SEASON, pinned).map((page) => ({
    page: page.href,
    tab: { id: page.href, label: page.label },
    about: page.about,
    icon: page.icon as IconName,
    on: "all",
  }));
}

const sectionOf = (item: MoreItem): string | undefined =>
  isBeside(item.page) ? BESIDE_SECTION : SECTION_OF[item.page];

const FULL = "Six pages at most. Unpin one first.";
/** The six are shared with Everything, which can pin pages this list does not have. */
const FULL_ELSEWHERE = "Six pages are pinned, some only on Everything. Unpin one there first.";

function useEditing(pinned: Pins) {
  const [editing, setEditing] = useState(false);
  const [full, setFull] = useState(false);
  return {
    editing,
    full,
    toggle: () => {
      setFull(false);
      setEditing((on) => !on);
    },
    pin: (id: string) => setFull(!pinned.toggle(hrefOf(id))),
  };
}

/** The pages of a group. The one beside League shows three; all of them while editing, so
 * that each can be pinned. */
function shownIn(title: string, items: readonly MoreItem[], editing: boolean) {
  const theirs = items.filter((item) => sectionOf(item) === title);
  if (title !== BESIDE_SECTION || editing) return theirs;
  return theirs.filter((item) => !underPlayers(item.page)).slice(0, BESIDE_SHOWN);
}

/** Where each page of this list stands: pinned ones first, then what matters now, then the
 * groups. No page twice. */
export function arrange(
  items: readonly MoreItem[],
  pinned: readonly string[],
  now: number,
  over = false,
  editing = false,
): {
  readonly yours: readonly MoreItem[];
  readonly top: readonly MoreItem[];
  readonly groups: readonly { readonly title: string; readonly items: readonly MoreItem[] }[];
} {
  const yours = pinned.flatMap((href) => items.filter((item) => hrefOf(item.tab.id) === href));
  const free = items.filter((item) => !yours.includes(item));
  const top = nowPages(now, over)
    .flatMap((page) => free.filter((item) => item.page === page))
    .slice(0, 5);
  const rest = free.filter((item) => !top.includes(item));
  const groups = SECTIONS.map((title) => ({
    title,
    items: shownIn(title, rest, editing),
  }));
  return { yours, top, groups };
}

type Search = Pick<typeof import("../site/jump-list"), "find" | "PLACES">;

/** The pages of this list that fit what was typed: as site search finds them, best first,
 * then those whose name or line holds every typed word. */
function useFinder(typed: string): (items: readonly MoreItem[]) => readonly MoreItem[] {
  const [search, setSearch] = useState<Search | null>(null);
  const asking = typed.trim() !== "";
  useEffect(() => {
    if (!asking || search !== null) return undefined;
    let live = true;
    void import("../site/jump-list")
      .then(({ find, PLACES }) => {
        if (live) setSearch({ find, PLACES });
      })
      // Names and lines are still searched; the next search asks again.
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [asking]);
  const asked = typed.toLowerCase().split(/\s+/).filter(Boolean);
  return (items) => {
    const byHref = new Map(items.map((item) => [hrefOf(item.tab.id), item]));
    const places = search?.PLACES.filter(({ href }) => byHref.has(href ?? "")) ?? [];
    const found = search?.find(typed, places) ?? [];
    const said = items.filter((item) => {
      const text = `${item.tab.label} ${item.about}`.toLowerCase();
      return asked.every((word) => text.includes(word));
    });
    return [...new Set([...found.flatMap(({ href }) => byHref.get(href ?? "") ?? []), ...said])];
  };
}

/** While the person reads the list: what every page here shares, and the one script behind
 * Standings and seven more of the pages (MovesPanel), so those open at once. The other
 * pages' code waits until theirs is opened. */
function useStandingsSoon(): void {
  useEffect(() => {
    loadMorePage("standings").catch(() => undefined);
  }, []);
}

function tileActions(
  onPick: Props["onPick"],
  items: readonly MoreItem[],
  pinned: Pins,
  edit: ReturnType<typeof useEditing>,
): TileActions {
  return {
    onPick,
    // Fetched as a finger or the keyboard lands on a row, a moment before the tap ends; a
    // failure is said when the page is opened.
    onSoon: (id) => {
      const item = items.find(({ tab }) => tab.id === id);
      if (item !== undefined && !isBeside(id)) void loadMorePage(item.page).catch(() => undefined);
    },
    editing: edit.editing,
    pinned: (id) => pinned.list.includes(hrefOf(id)),
    onPin: edit.pin,
  };
}

/** The last tile of the players' block: the group of pages in the menu. */
const ALL_PLAYERS = (
  <a class="otl-tile" href={PLAYERS_HREF}>
    <span class="otl-tile-icon">
      <Icon name="shirt" size={20} />
    </span>
    <span class="otl-tile-words">
      <strong>All about players</strong>
    </span>
  </a>
);

export function MoreList(props: Props): JSX.Element {
  const lines = useLinesNow(props);
  const play = usePlay(props);
  const pinned = usePins(props.storage);
  const items = [...useItems(props, lines, play), ...useBeside(props, pinned.list)];
  const fromCard = items.some(
    ({ page }) => page === "standings" || page === "luck" || page === "regret",
  );
  // Off the season, or before the draft, the first tab is called something else.
  const playing = props.firstTab === undefined || props.firstTab === FIRST_TAB.label;
  const read = useFirstLines(props, play !== null && playing && fromCard);
  const edit = useEditing(pinned);
  const [typed, setTyped] = useState("");
  const found = useFinder(typed);
  const dates = useDatesLine(props, items);
  useStandingsSoon();
  const entry = (item: MoreItem): MoreEntry => ({
    id: item.tab.id,
    label: item.tab.label,
    about: item.about,
    icon: item.icon,
    line: item.page === "rules" ? dates : lines[item.page],
  });
  const actions = tileActions(props.onPick, items, pinned, edit);
  const { yours, top, groups } = arrange(
    items,
    pinned.list,
    props.now(),
    props.firstTab === OFF_SEASON,
    edit.editing,
  );
  const move = (id: string, by: -1 | 1): void =>
    pinned.move(
      hrefOf(id),
      by,
      yours.map((item) => hrefOf(item.tab.id)),
    );
  return (
    <section class="ots-card otl-menu" aria-labelledby={MORE_TITLE_ID}>
      <Bar typed={typed} onTyped={setTyped} editing={edit.editing} onEdit={edit.toggle} />
      {edit.editing && (
        <p class="otl-menu-note">
          Tap a page to pin it under Yours, six at most. Pins stay on this device.
        </p>
      )}
      <p class="otl-menu-note" role="status">
        {edit.full && (yours.length < pinned.list.length ? FULL_ELSEWHERE : FULL)}
      </p>
      {typed.trim() !== "" ? (
        <Found entries={found(items).map(entry)} actions={actions} fresh={read} />
      ) : (
        <>
          <NowRows entries={top.map(entry)} actions={actions} fresh={read} />
          <TileGroup
            title="Yours"
            entries={yours.map(entry)}
            actions={actions}
            fresh={read}
            onMove={move}
          />
          {groups.map((group) => (
            <TileGroup
              key={group.title}
              title={group.title}
              entries={group.items.map(entry)}
              actions={actions}
              fresh={read}
              last={group.title === BESIDE_SECTION && !edit.editing ? ALL_PLAYERS : undefined}
            />
          ))}
        </>
      )}
      <a class="otl-menu-all" href="/app/all/">
        Everything in Handcuff
      </a>
    </section>
  );
}

function Bar(props: {
  readonly typed: string;
  readonly onTyped: (typed: string) => void;
  readonly editing: boolean;
  readonly onEdit: () => void;
}): JSX.Element {
  return (
    <div class="otl-menu-bar">
      <label>
        <span class="otl-sr">Find a page</span>
        <input
          type="search"
          placeholder="Find a page"
          value={props.typed}
          onInput={(e) => props.onTyped(e.currentTarget.value)}
        />
      </label>
      <button type="button" class="ot-btn" onClick={props.onEdit}>
        {props.editing ? "Done" : "Edit"}
      </button>
    </div>
  );
}

function Found(props: {
  readonly entries: readonly MoreEntry[];
  readonly actions: TileActions;
  readonly fresh: boolean;
}): JSX.Element {
  if (props.entries.length === 0) {
    return (
      <p class="otl-menu-note" role="status">
        No page fits that. Try a shorter word.
      </p>
    );
  }
  return <TileGroup title="Found" {...props} />;
}

function NowRows(props: {
  readonly entries: readonly MoreEntry[];
  readonly actions: TileActions;
  readonly fresh: boolean;
}): JSX.Element | null {
  if (props.entries.length === 0) return null;
  return (
    <div class="otl-menu-group otl-menu-now">
      <h2>Now</h2>
      <ul>
        {props.entries.map((entry) => (
          <li key={entry.id}>
            <button type="button" {...pressProps(entry, props.actions)}>
              <span class="otl-menu-tile">
                <Icon name={entry.icon} size={22} />
              </span>
              <MenuWords
                id={`otl-about-${entry.id}`}
                label={entry.label}
                about={entry.about}
                line={entry.line}
                fresh={props.fresh}
              />
              <span class="otl-menu-go">
                <Icon name="chevron-right" />
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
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
