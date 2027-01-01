/** "Everything" (/app/all/): every page in groups of what people want, what fits today
 * first, and a field that filters as you type. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { ESPN_CHOICE_KEY, loadChoice, YAHOO_CHOICE_KEY } from "../league/choice";
import { sampleAddress } from "../sample/pages";
import { useProbeState } from "../site/account-probe";
import { Icon } from "../site/Icon";
import { usePins, type Pins } from "../site/pinned";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";
import { ENTRIES, GROUPS, isNew, matching, type Entry } from "./entries";
import { noteOpened, opened } from "./opened";
import { fitting, groupsFor } from "./season";
import { ADDRESS as PUZZLE, todayLine } from "../whoisit/today";

export const ALL_PAGE = "/app/all/";
/** How many groups are open when the page is. */
const OPEN = 2;

interface Shared {
  /** How today's puzzle stands in this browser. */
  readonly puzzle: string;
  readonly now: Date;
  readonly onOpen: (href: string) => void;
  /** The pinned pages; `editing` shows a pin at the end of each row. */
  readonly pins: Pins;
  readonly editing: boolean;
  readonly onPin: (href: string) => void;
  /** Known to be signed out: the pages that need no account say so. */
  readonly signedOut: boolean;
}

function Row({
  entry,
  moving,
  ...shared
}: Shared & { readonly entry: Entry; readonly moving?: readonly string[] | undefined }) {
  const { now, onOpen, pins, editing, signedOut } = shared;
  const pinned = pins.list.includes(entry.href);
  return (
    <li class={editing ? "ota-editing" : undefined}>
      <a class="ota-row" href={entry.href} onClick={() => onOpen(entry.href)}>
        <span class="ota-mark">
          <Icon name={entry.icon} size={20} />
        </span>
        <span class="ota-words">
          <span class="ota-name">
            {entry.label}
            {isNew(entry, now) && <span class="ota-new">New</span>}
            {signedOut && entry.open && <span class="ota-new">No account needed</span>}
          </span>
          <span class="ota-line">
            {entry.href === PUZZLE ? `${entry.line} ${shared.puzzle}.` : entry.line}
          </span>
        </span>
        {!editing && <Icon name="chevron-right" size={18} />}
      </a>
      {editing && moving !== undefined && <Move entry={entry} shown={moving} onMove={pins.move} />}
      {editing && (
        <button
          type="button"
          class="ot-btn ota-pin"
          aria-pressed={pinned}
          aria-label={`${entry.label}, ${pinned ? "pinned" : "not pinned"}`}
          onClick={() => shared.onPin(entry.href)}
        >
          {pinned ? "Unpin" : "Pin"}
        </button>
      )}
    </li>
  );
}

function Move(props: {
  readonly entry: Entry;
  readonly shown: readonly string[];
  readonly onMove: Pins["move"];
}): JSX.Element {
  const { entry, shown, onMove } = props;
  const at = shown.indexOf(entry.href);
  return (
    <>
      {([-1, 1] as const).map((by) => (
        <button
          key={by}
          type="button"
          class="ot-btn ota-pin"
          aria-label={`Move ${entry.label} ${by < 0 ? "up" : "down"}`}
          disabled={at + by < 0 || at + by >= shown.length}
          onClick={() => onMove(entry.href, by, shown)}
        >
          {by < 0 ? "Up" : "Down"}
        </button>
      ))}
    </>
  );
}

function List({
  entries,
  moving,
  ...shared
}: Shared & {
  readonly entries: readonly Entry[];
  readonly moving?: readonly string[];
}) {
  return (
    <ul class="ota-list ots-list2">
      {entries.map((entry) => (
        <Row key={entry.href} entry={entry} moving={moving} {...shared} />
      ))}
    </ul>
  );
}

const byHref = (hrefs: readonly string[]): readonly Entry[] =>
  hrefs.flatMap((href) => ENTRIES.filter((e) => e.href === href));

function Titled({
  title,
  hrefs,
  ordered,
  ...shared
}: Shared & {
  readonly title: string;
  readonly hrefs: readonly string[];
  /** Editing puts these in order (the pinned ones). */
  readonly ordered?: boolean;
}) {
  const entries = byHref(hrefs);
  if (entries.length === 0) return null;
  return (
    <section class="ots-card" aria-label={title}>
      <h2>{title}</h2>
      <List
        entries={entries}
        {...shared}
        {...(ordered === true ? { moving: entries.map((e) => e.href) } : {})}
      />
    </section>
  );
}

/** Whether the League page has a league here, so its pages need no note. */
function connected(storage: TextStore): boolean {
  try {
    return (
      loadChoice(storage) !== null ||
      [ESPN_CHOICE_KEY, YAHOO_CHOICE_KEY].some((key) => storage.getItem(key) !== null)
    );
  } catch {
    return false; // blocked storage: say what the pages need
  }
}

/** What the League pages need, and to someone signed out, where to look around first. */
function LeagueNote({ signedOut }: { readonly signedOut: boolean }): JSX.Element {
  return (
    <p class="ota-note">
      The League pages need your league connected.
      {signedOut && (
        <>
          {" "}
          <a href={sampleAddress(null)}>Look around on a sample league.</a>
        </>
      )}
    </p>
  );
}

function Groups({ linked, ...shared }: Shared & { readonly linked: boolean }): JSX.Element {
  return (
    <>
      {/* `now` is the time the page opened, so no group moves under a finger. */}
      {groupsFor(shared.now, GROUPS, "Getting ready to draft", "After the season")
        .map((group) => ({ group, entries: ENTRIES.filter((e) => e.group === group && !e.inside) }))
        .filter(({ entries }) => entries.length > 0)
        .map(({ group, entries }, at) => (
          <details key={group} class="ots-card ota-group" open={at < OPEN}>
            <summary>
              <h2>{group}</h2>
            </summary>
            {!linked && entries.some((e) => e.league) && (
              <LeagueNote signedOut={shared.signedOut} />
            )}
            <List entries={entries} {...shared} />
          </details>
        ))}
    </>
  );
}

function Found({ typed, ...shared }: Shared & { readonly typed: string }): JSX.Element {
  const entries = matching(typed);
  return (
    <section class="ots-card" aria-label="Found">
      <p role="status" class="ota-note">
        {entries.length === 0
          ? "No page fits that. Try a shorter word."
          : `${entries.length} ${entries.length === 1 ? "page" : "pages"}`}
      </p>
      <List entries={entries} {...shared} />
    </section>
  );
}

export function EverythingApp(props: {
  readonly storage: TextStore;
  readonly now?: Date;
}): JSX.Element {
  const [now] = useState(() => props.now ?? new Date());
  const [lately] = useState(() => opened(props.storage));
  const [typed, setTyped] = useState("");
  const [editing, setEditing] = useState(false);
  const [full, setFull] = useState(false);
  const pins = usePins(props.storage);
  const [keyed] = useState(() => loadRemembered(props.storage).token !== "");
  const probe = useProbeState();
  const signedOut = !keyed && probe?.google === true && !probe.signedIn;
  const shared = {
    now,
    puzzle: todayLine(props.storage, now),
    signedOut,
    onOpen: (href: string) => noteOpened(props.storage, href),
    pins,
    editing,
    onPin: (href: string) => setFull(!pins.toggle(href)),
  };
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        help="everything"
        heading="Everything"
        line="Every page, by what you want to know."
      />
      <div class="ots-page">
        <label class="ota-search">
          <span class="ota-sr">Find a page</span>
          <input
            type="search"
            placeholder="Find a page"
            value={typed}
            onInput={(e) => setTyped(e.currentTarget.value)}
          />
        </label>
        <div class="ota-edit">
          <button
            type="button"
            class="ot-btn"
            onClick={() => {
              setFull(false);
              setEditing((on) => !on);
            }}
          >
            {editing ? "Done" : "Edit"}
          </button>
          {editing && <p class="ota-note">Pin up to six pages. They stay on this device.</p>}
          {full && (
            <p class="ota-note" role="alert">
              Six pages at most. Unpin one first.
            </p>
          )}
        </div>
        {typed.trim() === "" ? (
          <>
            <Titled title="Yours" hrefs={pins.list} ordered {...shared} />
            <Titled title="Good for today" hrefs={fitting(now)} {...shared} />
            <Titled title="Opened lately" hrefs={lately} {...shared} />
            <Groups linked={connected(props.storage)} {...shared} />
          </>
        ) : (
          <Found typed={typed} {...shared} />
        )}
      </div>
      <SiteFooter current={ALL_PAGE} />
    </div>
  );
}
